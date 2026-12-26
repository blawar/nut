# Shared helpers for the nim / dauth / dragons clients in this package,
# modelled after nintendo.switch.common from kinnay/NintendoClients.

import os
import time
import requests
import urllib3
from urllib3.util import SKIP_HEADER
from Crypto.IO import PEM
from Fs.Cal0 import Cal0
from nut import Config
from nut import Print
from nut import Status

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

FIRMWARE_VERSIONS = {
	900: "9.0.0-4.0",
	901: "9.0.1-1.0",
	910: "9.1.0-1.0",
	920: "9.2.0-1.0",
	1000: "10.0.0-6.0",
	1001: "10.0.1-1.0",
	1002: "10.0.2-1.0",
	1003: "10.0.3-1.0",
	1004: "10.0.3-1.0",
	1010: "10.1.0-1.0",
	1011: "10.1.0-1.0",
	1020: "10.2.0-1.0",
	1100: "11.0.0-5.0",
	1101: "11.0.1-1.0",
	1200: "12.0.0-4.0",
	1201: "12.0.1-1.0",
	1202: "12.0.2-1.0",
	1203: "12.0.3-1.0",
	1210: "12.1.0-1.0",
	1300: "13.0.0-4.0",
	1310: "13.1.0-1.2",
	1320: "13.2.0-1.0",
	1321: "13.2.1-1.0",
	1400: "14.0.0-4.0",
	1410: "14.1.0-1.0",
	1411: "14.1.1-1.0",
	1412: "14.1.2-1.0",
	1500: "15.0.0-4.0",
	1501: "15.0.1-1.0",
	1600: "16.0.0-3.0",
	1601: "16.0.1-1.0",
	1602: "16.0.2-1.0",
	1603: "16.0.3-1.0",
	1610: "16.1.0-1.0",
	1700: "17.0.0-6.0",
	1701: "17.0.1-1.0",
	1800: "18.0.0-4.0",
	1801: "18.0.1-1.0",
	1810: "18.1.0-1.0",
	1900: "19.0.0-4.0",
	1901: "19.0.1-1.0",
	2000: "20.0.0-9.0",
	2001: "20.0.1-1.0",
	2010: "20.1.0-1.0",
	2011: "20.1.1-1.0",
	2015: "20.1.5-1.0",
	2020: "20.2.0-1.0",
	2030: "20.3.0-1.0",
	2040: "20.4.0-1.0",
	2050: "20.5.0-1.0",
	2100: "21.0.0-5.0",
	2101: "21.0.1-1.0",
	2110: "21.1.0-1.0",
	2120: "21.2.0-1.0",
	2200: "22.0.0-3.0",
	2210: "22.1.0-1.0",
	2250: "22.5.0-1.0",
	2300: "23.0.0-4.0",
	2301: "23.0.1-1.0",
	2350: "23.5.0-1.0",
	2360: "23.6.0-1.0",
}

LATEST_VERSION = 2360

USER_AGENT = 'NintendoSDK Firmware/%s (platform:NX; did:%s; eid:%s)'


nxCalibration = Cal0()
if not nxCalibration.readFile(Config.paths.calibration):
	raise EnvironmentError('Failed to read calibration data!')

with open(nxCalibration.getCertFile(), 'w') as sslCertFile:
	sslCertFile.write(PEM.encode(nxCalibration.sslCertificate, 'CERTIFICATE'))
	sslCertFile.write('\n')
	sslCertFile.write(PEM.encode(nxCalibration.extendedSslKey, 'RSA PRIVATE KEY'))


def parseSystemVersion(v):
	# Accepts 2301, "2301", "23.0.1", "23.0.1-1.0" or the hex form "00170001".
	if isinstance(v, int):
		return v

	v = str(v).strip().split('-')[0]

	if '.' in v:
		major, minor, micro = [int(x) for x in v.split('.')[:3]]
		return major * 100 + minor * 10 + micro

	if len(v) == 8:
		return int(v[2:4], 16) * 100 + int(v[4:6], 16) * 10 + int(v[6:8], 16)

	return int(v)

def systemVersion():
	# dAuth.sysDigest takes precedence over cdn.firmware; defaults to the latest known version
	v = Config.dauth.sysDigest
	if v is None:
		v = Config.cdn.firmware
	if v is None:
		return LATEST_VERSION
	return parseSystemVersion(v)

def systemVersionString(version):
	return "00%02x%02x%02x" % (version // 100, (version // 10) % 10, version % 10)

def firmwareVersion():
	if Config.cdn.firmware is None:
		return FIRMWARE_VERSIONS.get(systemVersion(), FIRMWARE_VERSIONS[LATEST_VERSION])
	# a full "x.y.z-a.b" string from nut.conf is used verbatim, shorter forms are looked up
	if '-' in str(Config.cdn.firmware):
		return str(Config.cdn.firmware)
	try:
		return FIRMWARE_VERSIONS.get(parseSystemVersion(Config.cdn.firmware), str(Config.cdn.firmware))
	except ValueError:
		return str(Config.cdn.firmware)

def userAgent():
	return USER_AGENT % (firmwareVersion(), nxCalibration.deviceId, Config.cdn.environment)

def nimHeaders(extra = None, accept = '*/*', start = None):
	# header order follows the nim requests captured in NintendoClients' tests
	headers = {
		'Accept': accept,
		'User-Agent': userAgent()
	}
	headers.update(extra or {})
	if start is not None:
		headers['Range'] = 'bytes=%d-' % start
	return headers

def request(method, url, headers, data = None, debug = False, raiseForbidden = True):
	# The console sends only the headers it sets, in its own order. A session without
	# default headers keeps ours in order, and urllib3 would add "Accept-Encoding:
	# identity" unless it is told to skip it.
	headers = dict(headers)
	if headers.get('Accept-Encoding') is None:
		headers['Accept-Encoding'] = SKIP_HEADER

	with requests.Session() as session:
		session.headers.clear()
		r = session.request(method, url, cert=nxCalibration.getCertFile(), headers=headers, data=data, verify=False, stream=True, proxies=Config.proxies.get(), timeout=15)

	log = Print.info if debug else Print.debug
	log('%s %s %s' % (method, str(r.status_code), url))
	log(r.request.headers)

	if raiseForbidden and r.status_code == 403:
		raise IOError('Request rejected by server! Check your cert ' + r.text + ', ' + url)

	return r

def writeResponse(r, f, titleId = None, name = None):
	size = int(r.headers.get('Content-Length', 0))
	written = 0

	if size >= 10000:
		s = Status.create(size, desc=name, unit='B')
		if titleId:
			s.id = titleId.upper()

		for chunk in r.iter_content(0x100000):
			f.write(chunk)
			s.add(len(chunk))
			written += len(chunk)

			if not Config.isRunning:
				break
		s.close()
	else:
		f.write(r.content)
		written += len(r.content)

	if size != 0 and written != size:
		raise ValueError('Downloaded data is not as big as expected (%s/%s)!' % (written, size))

	return written

def isValidCache(cacheFileName, expiration = 86400 * 4):
	if not os.path.isfile(cacheFileName):
		return False

	if Config.cdnCacheOnly:
		return True

	return not expiration or time.time() - os.path.getmtime(cacheFileName) < expiration
