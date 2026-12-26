# tigers (eticket publishing), see nintendo.switch.dragons from
# kinnay/NintendoClients for the other dragons hosts.

import base64
import json
from nut import Config
from cdn import common

def makeRequest(method, url, hdArgs={}, data = None, debug = False):
	headers = common.nimHeaders({'DeviceAuthorization': 'Bearer ' + Config.dauthTigersToken.get()})
	headers.update(hdArgs)
	return common.request(method, url, headers, data = data, debug = debug)

class Cetk:
	def __init__(self, j):
		try:
			self.ticket = base64.b64decode(j['etickets'][0])
			self.cert = b''.join(base64.b64decode(cert) for cert in j['cert_chain'])
		except:
			print('json: %s' % str(j))
			raise

def cetk(rightsID):
	payload = json.dumps({
		"certificate": base64.b64encode(common.nxCalibration.rsa2048ETicketCertificate).decode(),
		"titles": [{'rights_id': rightsID[0:16].lower(), 'key_id': rightsID[16:32].lower()}]
	})
	r = makeRequest('POST', 'https://tigers.hac.%s.dragons.nintendo.net/v1/etickets/publish' % Config.cdn.environment, hdArgs={'Content-Type': 'application/json'}, data = payload)

	if r.status_code in (204, 400, 404): # no content
		return None

	return Cetk(r.json())
