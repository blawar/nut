# sun (system update meta), modelled after nintendo.switch.sun from
# kinnay/NintendoClients.
#
# Server reference: sun.md
# - No edge token required (device certificate only)
# - GET /v1/system_update_meta?device_id=...

from nut import Config
from nut import Print
import cdn
from cdn import common

class SunError(IOError):
	def __init__(self, error):
		self.code = error.get('code')
		self.message = error.get('message')
		super().__init__('sun error (%s) %s' % (self.code, self.message))

def systemUpdateMeta():
	url = 'https://sun.hac.%s.d4c.nintendo.net/v1/system_update_meta?device_id=%s' % (
		Config.cdn.environment, cdn.nxCalibration.deviceId)

	headers = {
		'User-Agent': common.userAgent(),
		'Accept': 'application/json'
	}

	r = common.request('GET', url, headers)

	if r.status_code != 200:
		# Still try to parse a structured error if present
		try:
			j = r.json()
			if isinstance(j, dict) and isinstance(j.get('error'), dict):
				raise SunError(j['error'])
		except (ValueError, SunError):
			raise
		Print.error('sun: system_update_meta returned HTTP %d' % r.status_code)
		raise IOError('sun: system_update_meta returned HTTP %d' % r.status_code)

	try:
		j = r.json()
	except ValueError:
		raise IOError('sun: response is not JSON')

	if not isinstance(j, dict):
		raise IOError('sun: unexpected response format')

	if isinstance(j.get('error'), dict):
		raise SunError(j['error'])

	return j
