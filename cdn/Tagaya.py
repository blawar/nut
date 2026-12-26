from nut import Config
import cdn

def versionList(platform):
	r = cdn.makeEdgeRequest('GET', 'https://tagaya.%s.%s.eshop.nintendo.net/tagaya/%s_versionlist' % (platform, Config.cdn.environment, platform), accept = 'application/json')
	j = r.json()
	result = {}

	if isinstance(j, dict) and j.get('error'):
		return result

	for i in j['titles']:
		if 'id' in i and 'version' in i:
			result[i['id']] = i['version']
	return result

def hacVersionList():
	return versionList('hac')

def beeVersionList():
	return versionList('bee')
