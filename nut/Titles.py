#!/usr/bin/python3
# -*- coding: utf-8 -*-
import os
import re
import atexit
import time
import json
import nut
from nut import Title
import operator
from nut import Config
from nut import Print
import threading
import zstandard
from nut import Simba

try:
	import cdn
except BaseException:
	pass

titles = None
nsuIdMap = {}
regionTitles = {}

def regionPath(region, language):
	return 'titledb/%s.%s.json.zst' % (region, language)

def readJsonFile(path):
	'''json from path; .zst files are decompressed in memory'''
	with open(path, 'rb') as f:
		if path.endswith('.zst'):
			with zstandard.ZstdDecompressor().stream_reader(f) as r:
				return json.loads(r.read())
		return json.loads(f.read().decode('utf-8-sig'))

def writeJsonFile(obj, path):
	'''json to path; .zst files are a single zstd frame (checksum + content size), written atomically'''
	if not path.endswith('.zst'):
		return nut.writeJson(obj, path)
	os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
	tmpName = path + '.tmp'
	try:
		raw = json.dumps(obj, indent=4, sort_keys=True, ensure_ascii=False).encode('utf-8')
		with open(tmpName, 'wb') as f:
			f.write(zstandard.ZstdCompressor(level=TITLES_ZST_LEVEL, write_checksum=True, threads=-1).compress(raw))
		os.replace(tmpName, path)
	except BaseException:
		try:
			os.unlink(tmpName)
		except BaseException:
			pass
		raise

# def reset():
#	global titles
#	titles = None

migrateLock = threading.Lock()
migrated = False

def migrateOnce():
	'''runs migrateToZst the first time titledb is touched in a process; a no-op once no region .json is left'''
	global migrated
	with migrateLock:
		if migrated:
			return
		migrated = True
		if os.path.isdir('titledb'):
			migrateToZst()

def data(region=None, language=None):
	global regionTitles
	global titles

	migrateOnce()

	if region:
		if region not in regionTitles:
			regionTitles[region] = {}

		if language not in regionTitles[region]:
			filePath = regionPath(region, language)
			legacyPath = filePath[:-len('.zst')]
			if os.path.isfile(filePath):
				regionTitles[region][language] = loadTitlesJson(filePath)
			elif os.path.isfile(legacyPath):
				# uncompressed leftover: read it, the next saveRegion writes the .zst
				regionTitles[region][language] = loadTitlesJson(legacyPath)
			else:
				try:
					os.mkdir('titledb')
				except BaseException:
					pass

				url = 'https://raw.githubusercontent.com/blawar/titledb/master/%s.%s.json.zst' % (region, language)
				nut.downloadFile(url, filePath)
				if os.path.isfile(filePath):
					regionTitles[region][language] = loadTitlesJson(filePath)
				else:
					regionTitles[region][language] = {}

		return regionTitles[region][language]

	if titles is None:
		load()
	return titles

def items(region=None, language=None):
	if region:
		return regionTitles[region][language].items()

	return titles.items()

def get(key, region=None, language=None):
	key = key.upper()

	if key not in data(region, language):
		t = Title.Title()
		t.setId(key)
		data(region, language)[key] = t
	return data(region, language)[key]

def getNsuid(id, region, language):
	id = int(id)

	map = data(region, language)

	# region maps are keyed by nsuId: direct hit first, the full scan only as a fallback
	t = map.get(str(id))
	if t is not None and t.nsuId == id:
		return t

	for t in map:
		if map[t].nsuId == id:
			return map[t]

	title = Title.Title()
	title.setNsuId(id)

	map[str(id)] = title
	return title

def getTitleId(id, region, language):
	id = id.upper()

	map = data(region, language)

	for t in map:
		if map[t].id == id:
			return map[t]

	return None

def hasNsuid(id, region, language):
	id = int(id)

	map = data(region, language)

	t = map.get(str(id))
	if t is not None and t.nsuId == id:
		return True

	for t in map:
		if map[t].nsuId == id:
			return True

	return False

def contains(key, region=None):
	return key in titles

def erase(id):
	id = id.upper()
	del titles[id]

def set(key, value):
	titles[key] = value


def keys(region=None, language=None):
	if region:
		return regionTitles[region][language].keys()

	if titles is None:
		return {}

	return titles.keys()

def loadTitleFile(path, silent=False):
	timestamp = time.perf_counter()
	with open(path, encoding="utf-8-sig") as f:
		loadTitleBuffer(f.read(), silent)
	Print.info('loaded ' + path + ' in ' + str(time.perf_counter() - timestamp) + ' seconds')

def loadTitleBuffer(buffer, silent=False):
	global nsuIdMap
	firstLine = True
	map = ['id', 'key', 'name']
	for line in buffer.split('\n'):
		line = line.strip()
		if len(line) == 0 or line[0] == '#':
			continue
		if firstLine:
			firstLine = False
			if re.match(r'[A-Za-z\|\s]+', line, re.I):
				map = line.split('|')

				i = 0
				while i < len(map):
					if map[i] == 'RightsID':
						map[i] = 'id'
					if map[i] == 'TitleKey':
						map[i] = 'key'
					if map[i] == 'Name':
						map[i] = 'name'
					i += 1
				continue

		t = Title.Title()
		t.loadCsv(line, map)

		if not isinstance(t.id, str):
			continue

		if 'nsuId' in map:
			nsuIdMap[t.nsuId] = t.id

		title = get(t.id, None, None)

		titleKey = title.key
		title.loadCsv(line, map)

		if not silent and titleKey != titles[t.id].key:
			Print.info('Added new title key for ' + str(titles[t.id].name) + '[' + str(t.id) + ']')


confLock = threading.Lock()

def loadTitlesJson(filePath='titledb/titles.json'):
	newTitles = {}
	confLock.acquire()
	try:
		if os.path.isfile(filePath):
			timestamp = time.perf_counter()
			for i, k in readJsonFile(filePath).items():
				newTitles[i] = Title.Title()
				newTitles[i].__dict__ = k
				newTitles[i].setId(i)

			Print.info('loaded ' + filePath + ' in ' + str(time.perf_counter() - timestamp) + ' seconds')
	except BaseException as e:
		print(f"load titles ({filePath}) json exception: {e}")

	confLock.release()
	return newTitles

# titles.json is too large for github (100MB file limit): nut only reads and writes titles.json (gitignored in
# titledb), and when a run has saved it, titles.json.zst is made from it once at exit, for pushing to titledb
TITLES_JSON = 'titledb/titles.json'
TITLES_ZST = TITLES_JSON + '.zst'
TITLES_ZST_LEVEL = 10
titlesJsonSaved = False

def compressTitlesJson():
	'''titles.json.zst from titles.json: a single standard zstd frame (checksum, content size, window well under the
	8MB decoders must support), so the zstd cli, 7-Zip, Ark, Python's compression.zstd and the like can unpack it'''
	tmpName = TITLES_ZST + '.tmp'
	with open(TITLES_JSON, 'rb') as rf, open(tmpName, 'wb') as f:
		zstandard.ZstdCompressor(level=TITLES_ZST_LEVEL, write_checksum=True, threads=-1).copy_stream(rf, f, size=os.path.getsize(TITLES_JSON))
	os.replace(tmpName, TITLES_ZST)
	Print.info('compressed ' + TITLES_JSON + ' to ' + TITLES_ZST)

def compressTitlesJsonIfSaved():
	if titlesJsonSaved:
		compressTitlesJson()

atexit.register(compressTitlesJsonIfSaved)

def decompressTitlesJson():
	'''titles.json from titles.json.zst, on a fresh checkout of titledb (only the .zst is tracked)'''
	tmpName = TITLES_JSON + '.tmp'
	with open(TITLES_ZST, 'rb') as rf, open(tmpName, 'wb') as f:
		zstandard.ZstdDecompressor().copy_stream(rf, f)
	os.replace(tmpName, TITLES_JSON)
	Print.info('decompressed ' + TITLES_ZST + ' to ' + TITLES_JSON)

def load():
	# outside the lock and before titles is set: an unreadable .zst has to stop the run, the next save() would
	# otherwise replace it with an almost empty titles.json
	if not os.path.isfile(TITLES_JSON) and os.path.isfile(TITLES_ZST):
		decompressTitlesJson()

	confLock.acquire()
	global titles
	titles = {}

	if os.path.isfile("titledb/titles.json"):
		timestamp = time.perf_counter()
		with open('titledb/titles.json', encoding="utf-8-sig") as f:
			try:
				items = json.loads(f.read()).items()
			except BaseException:
				Print.error('json file is corrupted: titledb/titles.json')
				confLock.release()
				return False
			for i, k in items:
				if i != '0100000000000816':
					titles[i] = Title.Title()
					titles[i].__dict__ = k
					titles[i].setId(i)

		Print.info('loaded titledb/titles.json in ' + str(time.perf_counter() - timestamp) + ' seconds')

		'''
	if os.path.isfile("titles.txt"):
		loadTitleFile('titles.txt', True)

	try:
		files = [f for f in os.listdir(Config.paths.titleDatabase) if f.endswith('.txt')]
		files.sort()

		for file in files:
			loadTitleFile(Config.paths.titleDatabase + '/' + file, False)
	except BaseException as e:
		Print.error('title load error: ' + str(e))
		'''
	confLock.release()
	# loadTxtDatabases()

def parsePersonalKeys(path):
	Print.info('loading personal keys ' + path)
	parsed_keys = {}
	with open(path, encoding='utf8', errors='ignore') as f:
		lines = f.readlines()

		for line in lines:
			if 'Ticket' in line:
				pass
			elif 'Rights ID' in line:
				rid = line.split(': ')[1].strip()
			elif 'Title ID' in line:
				tid = line.split(': ')[1].strip()
			elif 'Titlekey' in line:
				tkey = line.split(': ')[1].strip()

				if not tid.endswith('800'):
					parsed_keys[rid] = tkey

	for rightsId, key in parsed_keys.items():
		rightsId = rightsId.upper()
		key = key.upper()
		titleId = rightsId[0:16]
		title = get(titleId)
		if title.key != key:
			title.setId(rightsId)
			title.setKey(key)
			Print.info('Added new title key for %s[%s]' % (title.name, titleId))
		#print("{}|{}".format(k, v))

def loadTxtDatabases():
	confLock.acquire()

	if os.path.isfile("titles.txt"):
		loadTitleFile('titles.txt', True)

	try:
		files = sorted([f for f in os.listdir(Config.paths.titleDatabase) if f.endswith('.txt')])

		for file in files:
			if file.endswith('personal_keys.txt'):
				parsePersonalKeys(Config.paths.titleDatabase + '/' + file)
			else:
				loadTitleFile(Config.paths.titleDatabase + '/' + file, False)

	except BaseException as e:
		Print.error('title load error: ' + str(e))
	confLock.release()


def export(fileName='titles.txt', map=['id', 'rightsId', 'key', 'isUpdate', 'isDLC', 'isDemo', 'name', 'version', 'region', 'retailOnly']):
	buffer = ''

	buffer += '|'.join(map) + '\n'
	for key in sorted(titles):
		buffer += titles[key].serialize(map) + '\n'

	with open(fileName, 'w', encoding='utf-8') as csv:
		csv.write(buffer)

def saveTitlesJson(newTitles, fileName='titledb/titles.json'):
	confLock.acquire()
	try:
		j = {}

		for i in sorted(newTitles):
			k = newTitles[i]
			if not k.nsuId:
				continue
			if k.id and not k.rightsId:
				# a lookup only: get() would add an empty title to titles.json for every id not in it yet
				title = titles.get(k.id) if titles else None
				if title and title.rightsId:
					k.setId(title.rightsId)
			j[k.nsuId] = k.exportDict(True)
		writeJsonFile(cleanJson(j), fileName)

		# the .zst is on disk: drop the legacy uncompressed copy so it cannot be committed (titles.json stays, nut works on it)
		legacy = fileName[:-len('.zst')] if fileName.endswith('.zst') else None
		if legacy and legacy != TITLES_JSON and os.path.isfile(legacy):
			os.unlink(legacy)
	except BaseException:
		confLock.release()
		raise

	confLock.release()

def save(fileName='titledb/titles.json', full=True):
	confLock.acquire()
	try:
		j = {}
		for i in sorted(titles):
			k = titles[i]
			if not k.id or k.id == '0000000000000000':
				continue

			j[k.id] = k.exportDict(full=full)

		nut.writeJson(cleanJson(j), fileName)
		if fileName == TITLES_JSON:
			global titlesJsonSaved
			titlesJsonSaved = True
	except BaseException:
		confLock.release()
		raise

	confLock.release()

def saveRegion(region, language):
	saveTitlesJson(data(region, language), regionPath(region, language))

# (attribute, multi-line) of the free text a Title carries
TEXT_ATTRS = (('name', False), ('description', True), ('intro', True), ('publisher', False), ('developer', False))

def cleanJson(value, key=None):
	'''Simba.clean_whitespace on every string of an exported titledb value (a copy; the titles are not changed).
	description / intro keep their line breaks; an emptied text field other than name -> None.
	CLEAN_TEXT=0 returns the value unchanged.'''
	if Simba.env('CLEAN_TEXT').lower() in ('0', 'off', 'false', 'no'):
		return value
	return _cleanJson(value, key)

def _cleanJson(value, key=None):
	if isinstance(value, str):
		multiline = dict(TEXT_ATTRS).get(key, False)
		new = Simba.clean_whitespace(value, multiline)
		return None if new == '' and key in dict(TEXT_ATTRS) and key != 'name' else new
	if isinstance(value, dict):
		return {k: _cleanJson(v, k) for k, v in value.items()}
	if isinstance(value, list):
		return [_cleanJson(v) for v in value]
	return value

def regionModified(region, language):
	return os.path.getmtime(regionPath(region, language))

class Queue:
	def __init__(self):
		self.queue = []
		self.lock = threading.Lock()
		self.i = 0

	def add(self, id, skipCheck=False):
		self.lock.acquire()
		id = id.upper()
		if id not in self.queue and (skipCheck or self.isValid(id)):
			self.queue.append(id)
		self.lock.release()

	def shift(self):
		self.lock.acquire()
		if self.i >= len(self.queue):
			self.lock.release()
			return None

		self.i += 1

		r = self.queue[self.i-1]
		self.lock.release()
		return r

	def empty(self):
		return bool(self.size() == 0)

	def get(self, idx=None):
		if idx is None:
			return self.queue
		return self.queue[idx]

	def isValid(self, id):
		return contains(id)

	def load(self):
		try:
			with open('conf/queue.txt', encoding="utf-8-sig") as f:
				for line in f.read().split('\n'):
					self.add(line.strip())
		except BaseException:
			pass

	def size(self):
		return len(self.queue) - self.i

	def save(self):
		self.lock.acquire()
		try:
			with open('conf/queue.txt', 'w', encoding='utf-8') as f:
				for id in self.queue:
					f.write(id + '\n')
		except BaseException:
			pass
		self.lock.release()


global queue
queue = Queue()

REGION_JSON_RE = re.compile(r'^[A-Z]{2}\.[a-z]{2}\.json$')

def migrateToZst(directory='titledb', extra=(), delete=True):
	'''one-time: <dir>/<REGION>.<lang>.json (plus any file names in extra) -> .json.zst, then the .json is deleted.
	The .json is only deleted after the .zst has been decompressed again and matches it byte for byte.'''
	import hashlib

	def digest(stream):
		h = hashlib.sha256()
		for chunk in iter(lambda: stream.read(1 << 20), b''):
			h.update(chunk)
		return h.digest()

	names = sorted(n for n in os.listdir(directory) if REGION_JSON_RE.match(n) or n in extra)
	for name in names:
		src = os.path.join(directory, name)
		dst = src + '.zst'
		tmpName = dst + '.tmp'

		with open(src, 'rb') as rf, open(tmpName, 'wb') as f:
			zstandard.ZstdCompressor(level=TITLES_ZST_LEVEL, write_checksum=True, threads=-1).copy_stream(rf, f, size=os.path.getsize(src))

		with open(src, 'rb') as a, open(tmpName, 'rb') as b, zstandard.ZstdDecompressor().stream_reader(b) as d:
			if digest(a) != digest(d):
				os.unlink(tmpName)
				raise RuntimeError('zst verification failed: ' + src)

		srcSize = os.path.getsize(src)
		os.replace(tmpName, dst)
		if delete:
			os.unlink(src)
		Print.info('%s -> %s (%d -> %d bytes)' % (name, os.path.basename(dst), srcSize, os.path.getsize(dst)))

def saveAll(fileName='titledb/titles.json'):
	for region in Simba.REGIONS:
		for language in Simba.countryLanguages(region):
			saveTitlesJson(data(region, language), regionPath(region, language))

	save(fileName)