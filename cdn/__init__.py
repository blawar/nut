import io
import os
from hashlib import sha256
from binascii import hexlify as hx, unhexlify as uhx
from Fs.Pfs0 import Pfs0Stream
from Fs.Nca import Nca
from Fs.Cnmt import Cnmt
from Fs.File import MemoryFile
import nut
from nut import Config
from nut import Print
from nut import Status
from nut import Titles
from cdn import common
from cdn.common import nxCalibration, isValidCache
from cdn import Aqua, Atum, Atumn, Pegasus, Sun, Tigers

def makeEdgeRequest(method, url, hdArgs={}, start = None, end = None, accept = '*/*', token = None, debug = False):
	if token is None:
		token = Config.edgeToken.get()

	headers = common.nimHeaders({'X-Nintendo-DenebEdgeToken': token}, accept, start)
	headers.update(hdArgs)
	return common.request(method, url, headers, debug = debug)

def makeC1EdgeRequest(method, url, hdArgs={}, start = None, end = None, accept = '*/*', token = None, debug = False):
	return makeEdgeRequest(method, url, hdArgs, start, end, accept, Config.c1EdgeToken.get(), debug = debug)

def makeRequest(method, url, hdArgs={}, start = None, end = None, accept = '*/*'):
	headers = common.nimHeaders(None, accept, start)
	headers.update(hdArgs)
	return common.request(method, url, headers)

def download(url, f, titleId = None, name = None):
	return common.writeResponse(makeRequest('GET', url), f, titleId, name)

def downloadEdge(url, f, titleId = None, name = None, token = None):
	return common.writeResponse(makeEdgeRequest('GET', url, start = 0, token = token), f, titleId, name)

def downloadC1Edge(url, f, titleId = None, name = None):
	return downloadEdge(url, f, titleId, name, Config.c1EdgeToken.get())

def regions():
	# original return ['AR', 'AT', 'AU', 'BE', 'BG', 'BR', 'CA', 'HK', 'KR', 'CH', 'CL', 'CO', 'CY', 'CZ', 'DE', 'DK', 'EE', 'ES', 'FI', 'FR', 'GB', 'GR', 'HR', 'HU', 'IE', 'IT', 'JP', 'LT', 'LU', 'LV', 'MT', 'MX', 'NL', 'NO', 'NZ', 'PE', 'PL', 'PT', 'RO', 'RU', 'SE', 'SI', 'SK', 'US', 'ZA']
	return ['AR', 'BG', 'BR', 'CL', 'CO', 'CY', 'CZ', 'DK', 'EE', 'FI', 'GR', 'HR', 'HU', 'IE', 'IL', 'LT', 'LV', 'MT', 'NL', 'NO', 'PE', 'PL', 'PT', 'RO', 'SE', 'SI', 'SK', 'ZA', 'RU', 'CH', 'CA', 'IT', 'LU', 'BE', 'FR', 'AT', 'DE', 'CN', 'MX', 'ES', 'HK', 'KR', 'JP', 'NZ', 'AU', 'GB', 'US']

def calc_sha256(fPath):
	fSize = os.path.getsize(fPath)
	hash = sha256()

	with open(fPath, 'rb') as f:
		if fSize >= 10000:
			t = Status.create(fSize, unit='B', desc=os.path.basename(fPath))
			while True:
				buf = f.read(4096)
				if not buf:
					break
				hash.update(buf)
				t.update(len(buf))
			t.close()
		else:
			hash.update(f.read())

	return hash.hexdigest()

def version(titleId):
	"""Return the latest recommended version for a title.

	Superfly (/v1/t/<id>/dv and /v1/a/<id>/dv) is deprecated.
	Replacement: Pegasus GET /v1/apps/<titleId>/recommend-versions.

	Returns a string (to match the old Superfly.version API) or None if unknown.
	Prefers Application / Patch entries; falls back to the highest recommendVersion.
	"""
	if not titleId:
		return None
	try:
		j = Pegasus.recommendVersions(titleId)
	except Exception as e:
		Print.error('pegasus recommend-versions failed: %s' % e)
		return None

	if not isinstance(j, dict):
		return None

	entries = j.get('recommendVersions') or []
	if not entries:
		return None

	# Prefer Application or Patch; otherwise take the max recommendVersion
	preferred = None
	best = None
	for e in entries:
		if not isinstance(e, dict) or 'recommendVersion' not in e:
			continue
		try:
			v = int(e['recommendVersion'])
		except (TypeError, ValueError):
			continue
		cnmtType = e.get('cnmtType')
		if cnmtType in ('Application', 'Patch'):
			if preferred is None or v > preferred:
				preferred = v
		if best is None or v > best:
			best = v

	result = preferred if preferred is not None else best
	return str(result) if result is not None else None

def hacVersionList():
	# tagaya was shut down in 23.0.0, pegasus is the only version list server
	return Pegasus.hacVersionList()

def getAddOns(titleId):
	"""Return list of add-on (DLC) title ids for a base title.

	Replacement for Superfly.getAddOns (old /v1/a/<id>/dv).
	Uses Pegasus GET /v1/apps/<titleId>/recommend-versions and keeps
	entries whose cnmtType is AddOnContent.
	"""
	if not titleId:
		return []
	try:
		j = Pegasus.recommendVersions(titleId)
	except Exception as e:
		Print.error('pegasus recommend-versions failed: %s' % e)
		return []

	lst = []
	for e in (j or {}).get('recommendVersions') or []:
		if not isinstance(e, dict):
			continue
		if e.get('cnmtType') != 'AddOnContent':
			continue
		# cnmtId is the content meta id; for DLC the title id is usually derivable
		# from it. Prefer an explicit title id field if the server ever sends one.
		cid = e.get('titleId') or e.get('applicationId') or e.get('cnmtId')
		if not cid:
			continue
		cid = str(cid).upper()
		if not Titles.contains(cid):
			Print.info('New DLC found: ' + cid)
		try:
			Titles.get(cid, None, None).setVersion(int(e.get('recommendVersion', 0)))
		except Exception:
			pass
		lst.append(cid)
	return lst

def addFile(pfs0, name, data):
	f = pfs0.add(name, len(data))
	f.write(data)

def downloadSystemUpdate(version = None): # get system update
	if Config.dryRun:
		return None

	fileName = None

	for meta in Sun.systemUpdateMeta()['system_update_metas']:
		titleVersion = version or meta['title_version']

		metaNcaBuffer = io.BytesIO()
		ncaId = Atumn.downloadSystemMeta(meta['title_id'], titleVersion, metaNcaBuffer)

		if not ncaId:
			Print.error('Failed to download CNMT')
			continue

		systemCnmtNca = Nca(MemoryFile(metaNcaBuffer.getvalue(), 'r'))

		fileName = os.path.join(Config.paths.nspOut, 'System Update[%s][v%d].nsp' % (meta['title_id'], titleVersion))

		pfs0 = Pfs0Stream(fileName)
		addFile(pfs0, '%s.cnmt.nca' % ncaId, metaNcaBuffer.getvalue())

		for cnmt in systemCnmtNca[0]:
			if not isinstance(cnmt, Cnmt):
				continue

			for m in cnmt.metaEntries:
				Print.info('%s install %d' % (m.titleId, m.install))

				metaNcaBuffer = io.BytesIO()
				ncaId = Atumn.downloadMeta(m.titleId, m.version, metaNcaBuffer)

				if not ncaId:
					Print.error('Failed to download CNMT')
					continue

				addFile(pfs0, '%s.cnmt.nca' % ncaId, metaNcaBuffer.getvalue())

				cnmtNca = Nca(MemoryFile(metaNcaBuffer.getvalue(), 'r'))

				for contentCnmt in cnmtNca[0]:
					if not isinstance(contentCnmt, Cnmt):
						continue

					for c in contentCnmt.contentEntries:
						f = pfs0.add('%s.nca' % c.ncaId, c.size)
						Atumn.downloadContent(c.ncaId, f, m.titleId)

		pfs0.close()

	return fileName

def genericTicket(rightsId, masterKey, key = None):
	with open('Ticket.tik', 'rb') as intik:
		data = bytearray(intik.read())

	if key:
		data[0x180:0x190] = uhx(key)
	data[0x285] = masterKey
	data[0x2A0:0x2B0] = uhx(rightsId)
	return bytes(data)

def downloadTitle(titleId, version = None, key = None):
	if Titles.contains(titleId):
		t = Titles.get(titleId)
		Print.info('Downloading %s : %s %s\n' % (titleId, t.name, str(version)))
	else:
		Print.info('Downloading %s %s\n' % (titleId, str(version)))

	if Config.dryRun:
		return None

	if version is None:
		# Parameter name shadows the module-level version(); call Pegasus recommend-versions
		try:
			j = Pegasus.recommendVersions(titleId)
			entries = (j or {}).get('recommendVersions') or []
			preferred = best = None
			for e in entries:
				if not isinstance(e, dict) or 'recommendVersion' not in e:
					continue
				try:
					v = int(e['recommendVersion'])
				except (TypeError, ValueError):
					continue
				if e.get('cnmtType') in ('Application', 'Patch'):
					if preferred is None or v > preferred:
						preferred = v
				if best is None or v > best:
					best = v
			result = preferred if preferred is not None else best
			version = str(result) if result is not None else None
		except Exception as e:
			Print.error('pegasus recommend-versions failed: %s' % e)
			version = None

	Print.info('version %s\n' % (str(version)))

	metaNcaBuffer = io.BytesIO()

	ncaId = Atum.downloadMeta(titleId, version, metaNcaBuffer)

	if not ncaId:
		Print.error('Failed to download CNMT')
		return None

	cnmtNca = Nca(MemoryFile(metaNcaBuffer.getvalue(), 'r'))
	masterKey = int(cnmtNca.masterKey())

	fileName = nut.getName(titleId, version, key)

	pfs0 = Pfs0Stream(fileName)
	addFile(pfs0, '%s.cnmt.nca' % ncaId, metaNcaBuffer.getvalue())

	for cnmt in cnmtNca[0]:
		if not isinstance(cnmt, Cnmt):
			continue

		rightsId = titleId + hx(masterKey.to_bytes(8, byteorder='big')).decode()
		Print.info('RightsID = %s' % rightsId)

		cetk = None
		first = True
		for c in cnmt.contentEntries:
			if c.type > 5: # skip deltas and junk data
				Print.info('Skipping delta fragment')
				continue
			f = pfs0.add('%s.nca' % c.ncaId, c.size)
			Atum.downloadContent(c.ncaId, f, titleId)

			if first:
				first = False
				cetk = Atum.cetk(rightsId)

		if cetk:
			ticket, cert = cetk.ticket, cetk.cert
		else:
			if not key and titleId.endswith('800'):
				raise IOError('Failed to download update ticket')

			ticket = genericTicket(rightsId, masterKey, key)
			with open('Certificate.cert', 'rb') as incert:
				cert = incert.read()

		addFile(pfs0, '%s.tik' % rightsId, ticket)
		addFile(pfs0, '%s.cert' % rightsId, cert)

	pfs0.close()

	return fileName

def getPlatform(titleId):
	# bee (04xx title ids) is not supported, everything goes to hac
	return 'hac'
