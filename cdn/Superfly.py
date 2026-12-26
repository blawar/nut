import os
import json
import hashlib
from nut import Config
from nut import Print
from nut import Titles
import cdn
from cdn import common

CACHE_DIR = 'cache/superfly/'

def loadJson(fileName):
	try:
		with open(fileName, encoding="utf-8-sig") as f:
			return json.loads(f.read())
	except ValueError:
		return None

def makeJsonRequest(method, url, hdArgs={}, key = None, force = False):
	cacheFileName = CACHE_DIR + hashlib.md5(url.encode()).hexdigest()

	if key:
		key = CACHE_DIR + Config.cdn.environment + '/' + key
		# move caches stored under the url hash to the keyed location
		if common.isValidCache(cacheFileName) and not force:
			os.makedirs(os.path.dirname(key), exist_ok=True)
			os.replace(cacheFileName, key)
		cacheFileName = key

	j = None
	if common.isValidCache(cacheFileName) and not force:
		j = loadJson(cacheFileName)

	if not j:
		r = cdn.makeEdgeRequest(method, url, hdArgs)

		os.makedirs(os.path.dirname(cacheFileName), exist_ok=True)
		with open(cacheFileName, 'wb') as f:
			f.write(r.text.encode('utf-8'))

		j = r.json()

	if isinstance(j, dict) and j.get('error'):
		print('error: ' + url)
		return None

	return j

def getAddOns(titleId, shop_id=3, force = False):
	if not titleId:
		return []

	url = 'https://superfly.%s.%s.d4c.nintendo.net/v1/a/%s/dv' % (cdn.getPlatform(titleId), Config.cdn.environment, titleId)
	j = makeJsonRequest('GET', url, {}, '%d/a/%s/dv.json' % (shop_id, titleId), force = force)
	lst = []

	for i in j or []:
		id = i['title_id'].upper()

		if not Titles.contains(id):
			Print.info('New DLC found: ' + id)

		Titles.get(id, None, None).setVersion(int(i['version']))
		lst.append(id)

	return lst

def version(titleId):
	r = cdn.makeEdgeRequest('GET', 'https://superfly.%s.%s.d4c.nintendo.net/v1/t/%s/dv' % (cdn.getPlatform(titleId), Config.cdn.environment, titleId))
	j = r.json()

	if not isinstance(j, dict) or j.get('error') or 'version' not in j:
		return None

	return str(j['version'])
