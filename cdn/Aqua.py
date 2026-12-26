from nut import Config
from nut import Print
import cdn

def systemUpdateMeta():
	url = 'https://aqua.hac.%s.d4c.nintendo.net/required_system_update_meta?device_id=%s' % (
		Config.cdn.environment, cdn.nxCalibration.deviceId)

	r = cdn.makeRequest('GET', url, accept='application/json')

	if r.status_code != 200:
		Print.error('aqua: required_system_update_meta returned HTTP %d' % r.status_code)
		return None

	try:
		j = r.json()
	except ValueError:
		Print.error('aqua: response is not JSON')
		return None

	if not isinstance(j, dict) or j.get('error'):
		return None

	return j
