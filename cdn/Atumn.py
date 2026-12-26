# atumn (system and unsigned content), modelled after nintendo.switch.atumn
# from kinnay/NintendoClients.

from nut import Config
from nut import Print
import cdn

def host():
	return 'https://atumn.hac.%s.d4c.nintendo.net' % Config.cdn.environment

def contentId(titleId, version, systemUpdate=False):
	if version is None:
		raise IOError('content version not specified')

	titleId = str(titleId).lower()
	contentType = 's' if systemUpdate else 'a'

	r = cdn.makeRequest('HEAD', '%s/t/%s/%s/%d?device_id=%s' % (
		host(), contentType, titleId, int(version), cdn.nxCalibration.deviceId))

	if r.status_code != 200:
		Print.error('atumn: HEAD /t/%s/%s/%s returned HTTP %d' % (contentType, titleId, version, r.status_code))
		return None

	return r.headers.get('X-Nintendo-Content-ID')

def downloadContentMetadata(titleId, version, f, systemUpdate=False):
	ncaId = contentId(titleId, version, systemUpdate)

	if not ncaId:
		return None

	titleId = str(titleId).lower()
	contentType = 's' if systemUpdate else 'a'
	cdn.download('%s/c/%s/%s' % (host(), contentType, ncaId.lower()), f, titleId, '%s.nca' % ncaId)
	return ncaId

def downloadSystemMeta(titleId, version, f):
	return downloadContentMetadata(titleId, version, f, systemUpdate=True)

def downloadMeta(titleId, version, f):
	return downloadContentMetadata(titleId, version, f)

def downloadContent(ncaId, f, titleId=None):
	if not ncaId:
		Print.error('atumn: failed to download nca (no content id)')
		return None
	ncaId = ncaId.lower()
	if titleId is not None:
		titleId = str(titleId).lower()
	return cdn.download('%s/c/c/%s' % (host(), ncaId), f, titleId, '%s.nca' % ncaId)
