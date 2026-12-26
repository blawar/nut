from nut import Config
import cdn
from cdn import Tigers

def enforceUpdate(titleId):
	"""Only update titles (ending in 800) are supported by this module."""
	if not titleId or not str(titleId).lower().endswith('800'):
		raise IOError('only updates supported')

def url(titleId, path):
	return 'https://atum.%s.%s.d4c.nintendo.net/c1/%s' % (cdn.getPlatform(titleId), Config.cdn.environment, path)

def contentId(titleId, version):
	if version is None:
		raise IOError('content version not specified')

	titleId = str(titleId).lower()
	enforceUpdate(titleId)

	r = cdn.makeC1EdgeRequest('HEAD', url(titleId, 't/a/%s/%d?device_id=%s' % (titleId, int(version), cdn.nxCalibration.deviceId)))
	return r.headers.get('X-Nintendo-Content-ID')

def downloadMeta(titleId, version, f):
	ncaId = contentId(titleId, version)

	if not ncaId:
		return None

	titleId = str(titleId).lower()
	cdn.downloadC1Edge(url(titleId, '%s/c/a/%s' % (titleId, ncaId)), f, titleId, '%s.nca' % ncaId)
	return ncaId

def downloadContent(ncaId, f, titleId=None):
	if titleId is None:
		raise IOError('titleId is required')
	titleId = str(titleId).lower()
	enforceUpdate(titleId)
	return cdn.downloadC1Edge(url(titleId, '%s/c/c/%s' % (titleId, ncaId.lower())), f, titleId)

def cetk(rightsID):
	return Tigers.cetk(rightsID)
