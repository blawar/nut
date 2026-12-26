# dauth v8 client (system version 20.0.0 and later), modelled after
# nintendo.switch.dauth from kinnay/NintendoClients.

import sys
import json
import base64
import traceback
from Crypto.Cipher import AES
from Crypto.Hash import CMAC
from nut import Config
from nut import Keys
from nut import Print
from cdn import common

DAUTH_SOURCE = bytes.fromhex("8be45abcf987021523ca4f5e2300dbf0")

# fw_revision (system version hash) per system version, dauth v8 (20.0.0+)
SYSTEM_VERSION_HEX = {
	2000: "7147e1386c9b6c15d8f14e6ed68c4b9a7f28fb9b",
	2001: "0b2540e5cd7498dd61f6caeca5136c73d9b1d21a",
	2010: "fa9b24a1d97b9adf5fe462f7f0ee97e6ed6294d0",
	2011: "9ffad64d79dd150490201461bdf66c8db963f57d",
	2015: "0605c36a7aa2535fb8989a0d133a0b96b0d97a12",
	2020: "ad939aa8ed828aa87f8ca9c6231bc76697298b8d",
	2030: "c6061464f68281807f4780ae737392516d4813c7",
	2040: "cc744ded0c0eb7b0a71917a97ec00926427cd652",
	2050: "c7f472f9b64b7b0cba46a25e6a610f70613a4792",
	2100: "f6b2425b6888a66590db104fc734891696e0ecb3",
	2101: "066a75e6fab7316de34b88b60d229a0b2729e421",
	2110: "0d7a6334ddc3d637f69ec3976b17a260efd68fd4",
	2120: "ff8d6ddacae7c7fd1287e22c3c88bb961acb290c",
	2200: "da42070c4ad25840c9ee25344bde9d0a8584f5a9",
	2210: "1927752d2a83389d84e6d31c4c91710e04fa69aa",
	2250: "ae93061abbc7791fcf8d2f7e7b7b2d62163af697",
	2300: "c2663accb7490a6ccfe9bc4dfd120ca215490525",
	2301: "198d3f45b4044350ef6de12b8803f8774518800c",
	2350: "339c37339c46da04946d262147248e3f770ad9fa",
	2360: "77d3e3d61489bb1cc9ce004548c622fd80a24162",
}

# SDK version in the dauth user agent, per major system version
SDK_VERSION = {
	20: "20.5.4.0",
	21: "21.4.0.0",
	22: "22.2.0.0",
	23: "23.3.0.0",
}

USER_AGENT = "libcurl (nnDauth; 16f4553f-9eee-4e39-9b61-59bc7c99b7c8; SDK %s)"

API_VERSION = 8

CLIENT_ID_SCSI = 0x146C8AC7B8A0DB52
CLIENT_ID_ER = 0x16E96F76850156D1
CLIENT_ID_ATUM = 0x3117B250CAB38F45
CLIENT_ID_ESHOP = 0x41F4A6491028E3C4
CLIENT_ID_BCAT = 0x67BF9945B45248C6
CLIENT_ID_SATA = 0x6AC5A6873FE5F68C
CLIENT_ID_ACCOUNT_APPLET = 0x75FE236362FF5F8B
CLIENT_ID_ACCOUNT = 0x81333C548B2E876D
CLIENT_ID_NPNS = 0x83B72B05DC3278D7
CLIENT_ID_BAAS = 0x8F849B5D34778D8E
CLIENT_ID_BEACH = 0x93AF0ACB26258DE9
CLIENT_ID_UNKNOWN_2300 = 0x93C7E7DCE26642AA # preloaded since 23.0.0, purpose unknown
CLIENT_ID_SPROFILE = 0xBAD8156F44AC935A
CLIENT_ID_DRAGONS = 0xD5B6CAC2C1514C56
CLIENT_ID_SCSI_POLICY = 0xD98185ACB55994B4
CLIENT_ID_PCTL = 0xDC656EA03B63CF68
CLIENT_ID_PREPO = 0xDF51C436BC01C437
CLIENT_ID_PENNE = 0xE58171FE439390CE
CLIENT_ID_PEGASUS = 0xE95FDDF58447F117


def preloadedDeviceTokens(version):
	clientIds = [
		CLIENT_ID_BAAS,
		CLIENT_ID_PCTL,
		CLIENT_ID_BEACH,
		CLIENT_ID_PREPO,
		CLIENT_ID_ER,
		CLIENT_ID_PENNE,
		CLIENT_ID_ACCOUNT,
		CLIENT_ID_ACCOUNT_APPLET,
		CLIENT_ID_SCSI,
		CLIENT_ID_DRAGONS,
		CLIENT_ID_SPROFILE
	]
	if version >= 2300:
		clientIds.append(CLIENT_ID_UNKNOWN_2300)
	return clientIds

def preloadedEdgeTokens(version):
	clientIds = [
		(CLIENT_ID_BEACH, "akamai"),
		(CLIENT_ID_BCAT, "akamai"),
		(CLIENT_ID_SCSI_POLICY, "akamai"),
		(CLIENT_ID_SCSI, "akamai"),
		(CLIENT_ID_ESHOP, "akamai"),
		(CLIENT_ID_ATUM, "akamai"),
		(CLIENT_ID_ATUM, "fastly")
	]
	if version >= 2300:
		clientIds.append((CLIENT_ID_ATUM, "cloudfront"))
	if version >= 2200:
		clientIds.append((CLIENT_ID_PEGASUS, "akamai"))
	return clientIds


class DAuthError(IOError):
	UNAUTHORIZED_DEVICE = 4
	SYSTEM_UPDATE_REQUIRED = 7
	BANNED_DEVICE = 8
	INTERNAL_SERVER_ERROR = 9
	GENERIC = 14
	CHALLENGE_EXPIRED = 15
	WRONG_MAC = 16
	BROKEN_DEVICE = 17

	def __init__(self, error):
		self.code = int(error['code'])
		self.message = error['message']
		super().__init__('dauth error (%d) %s' % (self.code, self.message))


def keyGeneration():
	if Config.dauth.keyGeneration:
		return int(Config.dauth.keyGeneration)
	# 20.0.0 and later use the major system version as key generation
	return common.systemVersion() // 100

def userAgent():
	if Config.dauth.userAgent:
		return Config.dauth.userAgent
	major = common.systemVersion() // 100
	if major not in SDK_VERSION:
		raise IOError('unknown dauth SDK version for system version %d, set dAuth.userAgent' % common.systemVersion())
	return USER_AGENT % SDK_VERSION[major]

def fwRevision():
	if Config.dauth.fw_revision:
		return Config.dauth.fw_revision
	version = common.systemVersion()
	if version not in SYSTEM_VERSION_HEX:
		raise IOError('unknown fw_revision for system version %d, set dAuth.fw_revision' % version)
	return SYSTEM_VERSION_HEX[version]

def baseURL():
	return Config.dauth.baseURL or 'https://dauth-lp1.ndas.srv.nintendo.net/v%d/' % API_VERSION

def request(path, data, contentType):
	headers = {
		'Accept': '*/*',
		'User-Agent': userAgent(),
		'Content-Type': contentType,
		'X-Nintendo-PowerState': 'FA'
	}

	r = common.request('POST', baseURL() + path, headers, data = data, raiseForbidden = False)
	Print.debug(r.request.body)

	try:
		result = r.json()
	except ValueError:
		raise IOError('dauth returned HTTP %d: %s' % (r.status_code, r.text))

	Print.debug(result)

	if 'errors' in result:
		raise DAuthError(result['errors'][0])

	if r.status_code != 200:
		raise IOError('dauth returned HTTP %d: %s' % (r.status_code, r.text))

	return result


def clientIdInt(clientId):
	return clientId if isinstance(clientId, int) else int(clientId, 16)

def clientIdStr(clientId):
	return '%016x' % clientIdInt(clientId)

def decrypt(data, key):
	return AES.new(key, AES.MODE_ECB).decrypt(data)

def calculateMac(form, data):
	masterKey = Keys.masterKey(Keys.getMasterKeyIndex(keyGeneration()))

	key = decrypt(Keys.getKey('aes_kek_generation_source'), masterKey)
	key = decrypt(DAUTH_SOURCE, key)
	key = decrypt(data, key)

	mac = CMAC.new(key, ciphermod=AES)
	mac.update(form.encode())
	# dauth uses base64url without padding
	return base64.b64encode(mac.digest(), b"-_").decode().rstrip("=")

def challenge():
	return request('challenge', 'key_generation=%d' % keyGeneration(), 'application/x-www-form-urlencoded')

def requestTokens(tokenRequests, edgeTokens):
	version = common.systemVersion()
	if version < 2000:
		raise IOError('dauth v%d requires system version 20.0.0 or later' % API_VERSION)

	keyGen = keyGeneration()

	c = challenge()
	data = base64.b64decode(c["data"] + "==", "-_")

	systemVersion = common.systemVersionString(version)
	fw_revision = fwRevision()

	form = {
		"challenge": c["challenge"],
		"fw_revision": fw_revision,
		"ist": 'false',
		"key_generation": keyGen,
		"system_version": systemVersion,
		"token_requests": json.dumps(tokenRequests, separators=(',', ':')),
	}
	form = '&'.join(['%s=%s' % (key, value) for key, value in form.items()])
	Print.debug('urlencode for mac calc: ' + form)

	body = {
		"system_version": systemVersion,
		"fw_revision": fw_revision,
		"ist": False,
		"token_requests": tokenRequests,
		"key_generation": keyGen,
		"challenge": c["challenge"],
		"mac": calculateMac(form, data)
	}

	result = request('edge_tokens' if edgeTokens else 'device_auth_tokens', json.dumps(body, separators=(',', ':')), 'application/json')

	for client in result['results']:
		if 'error' in client:
			Print.error('dauth error for %s: %s' % (client.get('client_id'), client['error']))

	return result

def deviceTokens(clientIds):
	# Requests the full preload list like a real Switch does, client ids that
	# are not part of it are appended.
	preload = preloadedDeviceTokens(common.systemVersion())
	for clientId in clientIds:
		if clientIdInt(clientId) not in preload:
			preload.append(clientIdInt(clientId))
	return requestTokens([{"client_id": clientIdStr(clientId)} for clientId in preload], edgeTokens = False)

def edgeTokens(clientIds, vendorId = 'akamai'):
	preload = preloadedEdgeTokens(common.systemVersion())
	for clientId in clientIds:
		if (clientIdInt(clientId), vendorId) not in preload:
			preload.append((clientIdInt(clientId), vendorId))
	return requestTokens([{"client_id": clientIdStr(clientId), "vendor_id": vendor} for clientId, vendor in preload], edgeTokens = True)


def extractToken(result, clientId, key, vendorId = None):
	for client in result['results']:
		if client['client_id'].lower() != clientIdStr(clientId):
			continue
		if vendorId is not None and client.get('vendor_id') != vendorId:
			continue
		return client.get(key)

	return None

def saveTokens(result, prefix, key):
	# A real Switch preloads all tokens in one request, so store every token we
	# received; Config.EdgeToken / Config.DAuthToken pick them up from disk instead
	# of triggering another preload. Only akamai edge tokens are stored, since the
	# token files are not vendor-aware.
	for client in result['results']:
		if 'error' in client:
			continue
		if 'vendor_id' in client and client['vendor_id'] != 'akamai':
			continue
		token = client.get(key)
		if not token:
			continue
		with open("%s.%s.token" % (prefix, client['client_id'].lower()), "w") as f:
			f.write(token)

def getEdgeToken(clientId, vendorId = 'akamai'):
	print('Generating edge.token')
	try:
		result = edgeTokens([clientId], vendorId)
		saveTokens(result, 'edge', 'dtoken')

		token = extractToken(result, clientId, "dtoken", vendorId)
		if not token:
			Print.error('no edge token returned for %s (%s)' % (clientId, vendorId))
		return token
	except BaseException:
		traceback.print_exc(file=sys.stdout)
		return None

def getDauthToken(clientId):
	print('Generating dauth.token')
	try:
		result = deviceTokens([clientId])
		saveTokens(result, 'dauth', 'device_auth_token')

		token = extractToken(result, clientId, "device_auth_token")
		if not token:
			Print.error('no device token returned for %s' % clientId)
		return token
	except BaseException:
		traceback.print_exc(file=sys.stdout)
		return None
