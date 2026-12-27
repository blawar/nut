# Pegasus replaced the tagaya title version list server in system version 23.0.0.
#
# Known from NintendoClientsWiki / NintendoClients / 23.0.x nim:
#   url:         https://pegasus.hac.%.pegasus.srv.nintendo.net + /v1/versionlist
#                (nim builds it in one function; '%' is the environment, e.g. lp1)
#                was https://tagaya.hac.%.eshop.nintendo.net/tagaya/hac_versionlist
#   auth:        X-Nintendo-DenebEdgeToken, edge token for client id e95fddf58447f117 (vendor index 0)
#   headers:     unlike /v1/ratinglist, the versionlist request adds no
#                "Accept: application/json", so curl's default "Accept: */*" is sent
#                (the Markdown example shows application/json, but the real client does not)
#   ratinglist:  same host + /v1/ratinglist, with "Accept: application/json" and the same
#                edge token
#
# Version list format (from the 23.0.x ns parser: handler vtable 0x71003888a0, methods
# FUN_71000f8c64 / f8cfc / f8d18 / f8d7c, per-entry FUN_71000f8e58 / f8f00, finish FUN_71000f8a40):
#   {
#     "formatVersion": 2,          # optional; if present, anything other than 2 fails the parse
#     "lastModified": <u32>,       # optional; stored with the list (32-bit, so likely unix seconds)
#     "cnmts": [
#       {
#         "id": "<hex string>",    # required; parsed as a hex u64
#         "version": <u32>,        # required
#         "requiredVersion": <u32> # optional; defaults to version
#       },
#       ...
#     ]
#   }
# A cnmts entry missing id or version fails the whole parse on the console. Numbers are read
# through the 32-bit unsigned callback only. Each entry becomes a 16-byte
# {u64 id, u32 version, u32 required} record (the AvmVersionListEntry layout), written to the
# store in batches of 128. Paths other than the ones above are ignored.
# The old tagaya layout ({"titles": [{"id", "version", "required_version"}]}) is still accepted
# as a fallback. Unrecognized responses are dumped to cache/pegasus/ for inspection.
#
# Implemented endpoints (from pegasus.md):
#   GET  /v1/versionlist
#   GET  /v1/ratinglist
#   GET  /v1/apps/<title id>/recommend-versions
#   POST /v1/apps/search
#   GET  /v1/apps/<title id>/latest/platforms   (method documented as "?" in the reference)

import os
import json
from nut import Print
from nut import Config
import cdn
from cdn import Auth

VERSION_LIST_PATH = '/v1/versionlist'
RATING_LIST_PATH = '/v1/ratinglist'

FORMAT_VERSION = 2

edgeToken = None

def getEdgeToken():
	global edgeToken
	if edgeToken is None:
		edgeToken = Config.EdgeToken(Config.cdn.clientIds.get('pegasus', Auth.clientIdStr(Auth.CLIENT_ID_PEGASUS)))
	return edgeToken.get()

def host():
	return 'https://pegasus.hac.%s.pegasus.srv.nintendo.net' % Config.cdn.environment

def dumpResponse(r, kind='versionlist'):
	os.makedirs('cache/pegasus/', exist_ok=True)
	fileName = 'cache/pegasus/%s.%s.raw' % (kind, Config.cdn.environment)
	with open(fileName, 'wb') as f:
		f.write(r.content)
	Print.error('pegasus: unrecognized %s (%s, %s), raw response saved to %s' % (
		kind, r.status_code, r.headers.get('Content-Type'), fileName))

def normalizeTitleId(titleId):
	if isinstance(titleId, int):
		return '%016x' % (titleId & 0xFFFFFFFFFFFFFFFF)
	titleId = str(titleId).strip().lower()
	if titleId.startswith('0x'):
		titleId = titleId[2:]
	# Keep only hex digits and pad/truncate to 16
	titleId = ''.join(c for c in titleId if c in '0123456789abcdef')
	return titleId.zfill(16)[-16:]

def parseEntries(entries):
	"""Parse a list of title entries into {titleId: version}.

	Accepts both Pegasus (id/version/requiredVersion) and legacy Tagaya
	(id/version/required_version) field names. requiredVersion is currently
	discarded to preserve the historic return shape of hacVersionList().
	"""
	r = {}
	for i in entries:
		if not isinstance(i, dict) or 'id' not in i or 'version' not in i:
			continue
		try:
			version = int(i['version'])
		except (TypeError, ValueError):
			continue
		r[normalizeTitleId(i['id'])] = version
	return r

def parseVersionList(j):
	if not isinstance(j, dict):
		return None

	if j.get('error'):
		return None

	# pegasus /v1/versionlist (23.0.0+)
	if 'cnmts' in j:
		if 'formatVersion' in j and j['formatVersion'] != FORMAT_VERSION:
			Print.error('pegasus: unsupported formatVersion %s' % str(j.get('formatVersion')))
			return None
		if not isinstance(j['cnmts'], list):
			return None
		return parseEntries(j['cnmts'])

	# tagaya layout (fallback)
	if isinstance(j.get('titles'), list):
		return parseEntries(j['titles'])

	return None

def _getJson(path, kind, accept='application/json'):
	"""Common helper for simple GET endpoints that return JSON."""
	r = cdn.makeEdgeRequest('GET', host() + path, accept=accept, token=getEdgeToken())

	if r.status_code != 200:
		dumpResponse(r, kind)
		raise IOError('pegasus %s returned HTTP %d' % (kind, r.status_code))

	try:
		return r.json()
	except ValueError:
		dumpResponse(r, kind)
		raise IOError('pegasus %s is not JSON' % kind)

def hacVersionList():
	# Real client sends Accept: */* (not application/json). See header comments.
	r = cdn.makeEdgeRequest('GET', host() + VERSION_LIST_PATH, accept='*/*', token=getEdgeToken())

	if r.status_code != 200:
		dumpResponse(r, 'versionlist')
		raise IOError('pegasus version list returned HTTP %d' % r.status_code)

	try:
		j = r.json()
	except ValueError:
		dumpResponse(r, 'versionlist')
		raise IOError('pegasus version list is not JSON')

	result = parseVersionList(j)
	if result is None:
		dumpResponse(r, 'versionlist')
		raise IOError('pegasus version list format not recognized')

	return result

def ratingList():
	return _getJson(RATING_LIST_PATH, 'ratinglist')

def recommendVersions(titleId):
	"""GET /v1/apps/<title id>/recommend-versions

	Returns the JSON object containing at least:
	  recommendVersions: [
	    { cnmtId, cnmtType, recommendVersion },
	    ...
	  ]
	cnmtType is one of: Application, Patch, DataPatch, AddOnContent
	"""
	titleId = normalizeTitleId(titleId)
	path = '/v1/apps/%s/recommend-versions' % titleId
	return _getJson(path, 'recommend-versions')

def search(keys):
	"""POST /v1/apps/search

	keys: list of dicts, each with:
	  applicationId   – title id (str or int)
	  releaseVersion  – title version (int)

	Returns the JSON object:
	  {
	    "unfounds": [...],
	    "founds": [
	      { "applicationId", "releaseVersion", "platforms": [...] },
	      ...
	    ]
	  }
	"""
	if not isinstance(keys, (list, tuple)):
		raise TypeError('keys must be a list of {applicationId, releaseVersion} objects')

	body = {
		'keys': [
			{
				'applicationId': normalizeTitleId(k['applicationId']),
				'releaseVersion': int(k['releaseVersion']),
			}
			for k in keys
		]
	}

	# Build headers compatible with the rest of the CDN layer.
	try:
		from cdn import common
		headers = common.nimHeaders(
			{'X-Nintendo-DenebEdgeToken': getEdgeToken()},
			'application/json'
		)
		headers['Content-Type'] = 'application/json'
	except Exception:
		headers = {
			'Accept': 'application/json',
			'Content-Type': 'application/json',
			'X-Nintendo-DenebEdgeToken': getEdgeToken(),
		}

	r = cdn.common.request('POST', host() + '/v1/apps/search', headers, data=json.dumps(body))

	if r.status_code != 200:
		dumpResponse(r, 'apps-search')
		raise IOError('pegasus apps/search returned HTTP %d' % r.status_code)

	try:
		return r.json()
	except ValueError:
		dumpResponse(r, 'apps-search')
		raise IOError('pegasus apps/search is not JSON')

def latestPlatforms(titleId):
	"""GET /v1/apps/<title id>/latest/platforms

	The method verb is listed as "?" in the reference; GET is the natural choice
	and matches the pattern of the other /v1/apps/... endpoints.
	Returns the raw JSON response (structure not fully documented).
	"""
	titleId = normalizeTitleId(titleId)
	path = '/v1/apps/%s/latest/platforms' % titleId
	return _getJson(path, 'latest-platforms')
