# libInstaller.py

# Downloads everything OCR needs, once, into the NVDA configuration folder (ChaiChaimee\ThaiOCRPerfectMaker\bin):
#  - native packages as PyPI wheels that match this NVDA's Python and bitness, and
#  - the OpenThai model files and runtime code from Hugging Face, as the OCR.zip prototype does.
# Runs on the worker thread only (blocking network I/O). Wheels are checked against the SHA-256 that PyPI publishes
# and are only fetched from files.pythonhosted.org; model files are checked against the repository's SHA256SUMS
# and must come from huggingface.co or its CDN, over https.

import concurrent.futures
import hashlib
import http.client
import json
import os
import sys
import sysconfig
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import logHandler

from . import dataFolder
from . import libLoader

PYPI = "https://pypi.org/pypi/%s/%s/json"
HUB = "https://huggingface.co/%s/resolve/%s/%s"
CHECKSUMS = "SHA256SUMS"
HUB_HOSTS = ("huggingface.co", "hf.co")
ALLOWED_PREFIX = "https://files.pythonhosted.org/"
USER_AGENT = "NVDA-ThaiOCRPerfectMaker"
CHUNK = 256 * 1024
# Wheels are fetched at the same time, so one slow connection does not hold up the rest of a first install.
PARALLEL_DOWNLOADS = 3

# (distribution name, module it provides, versions to try for packages that belong to no set)
LIBRARIES = (
	("numpy", "numpy", ()),
	("opencv-python-headless", "cv2", ()),
	("onnxruntime", "onnxruntime", ()),
	("pyclipper", "pyclipper", ()),
	("pypdfium2", "pypdfium2", ("4.30.0",)),
)
# NumPy, OpenCV, ONNX Runtime and pyclipper are installed as one set, because their compiled parts must be built for the
# same NumPy generation (onnxruntime 1.18.1 cannot run with NumPy 2). The first set whose wheels all exist for this
# Python and bitness is used; for example 32-bit Python 3.11 has no modern onnxruntime and falls back to the legacy set.
# The ids must be listed in libLoader.KNOWN_SET_IDS.
PACKAGE_SETS = (
	("modern-1", {"numpy": "2.2.6", "opencv-python-headless": "4.11.0.86", "onnxruntime": "1.31.1", "pyclipper": "1.4.0"}),
	("legacy-1", {"numpy": "1.26.4", "opencv-python-headless": "4.10.0.84", "onnxruntime": "1.18.1", "pyclipper": "1.3.0.post5"}),
)

OFFLINE = "offline"
UNSUPPORTED = "unsupported"
CORRUPT = "corrupt"
EXTRACT = "extract"
CANCELLED = "cancelled"
RESTART = "restart"


class SetupError(Exception):
	def __init__(self, code, detail=""):
		super().__init__(code, detail)
		self.code = code
		self.detail = detail


def _suffixes():
	major, minor = sys.version_info[:2]
	platform = sysconfig.get_platform().replace("-", "_").replace(".", "_")
	suffixes = ["-cp%d%d-cp%d%d-%s.whl" % (major, minor, major, minor, platform)]
	suffixes.extend("-cp%d%d-abi3-%s.whl" % (major, abi, platform) for abi in range(minor, 1, -1))
	suffixes.append("-py3-none-%s.whl" % platform)
	return tuple(suffixes)


def findWheel(name, versions):
	online = False
	for version in versions:
		request = urllib.request.Request(PYPI % (name, version), headers={"User-Agent": USER_AGENT})
		try:
			with urllib.request.urlopen(request, timeout=60) as response:
				files = json.loads(response.read())["urls"]
		except (OSError, ValueError, KeyError, http.client.HTTPException):
			logHandler.log.debugWarning("ThaiOCRPerfectMaker: no PyPI answer for %s %s" % (name, version), exc_info=True)
			continue
		online = True
		for suffix in _suffixes():
			for item in files:
				if item.get("packagetype") == "bdist_wheel" and item.get("filename", "").endswith(suffix):
					return item
	raise SetupError(UNSUPPORTED if online else OFFLINE, name)


def _download(url, destination, cancelEvent, onFraction):
	if not url.startswith(ALLOWED_PREFIX):
		raise SetupError(CORRUPT, "unexpected download address")
	request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
	try:
		with urllib.request.urlopen(request, timeout=60) as response, open(destination, "wb") as output:
			total = int(response.headers.get("Content-Length") or 0)
			received = 0
			while True:
				if cancelEvent.is_set():
					raise SetupError(CANCELLED)
				block = response.read(CHUNK)
				if not block:
					break
				output.write(block)
				received += len(block)
				if total:
					onFraction(min(received / total, 1.0))
	except (OSError, http.client.HTTPException) as error:
		raise SetupError(OFFLINE, str(error))


def _digest(path):
	value = hashlib.sha256()
	with open(path, "rb") as source:
		for block in iter(lambda: source.read(1 << 20), b""):
			value.update(block)
	return value.hexdigest()


def _extract(archive, staging):
	root = os.path.realpath(staging)
	with zipfile.ZipFile(archive) as package:
		for member in package.namelist():
			if not os.path.realpath(os.path.join(root, member)).startswith(root + os.sep):
				raise SetupError(CORRUPT, "unsafe path in package")
		package.extractall(staging)


def _freeTarget(folder, distribution):
	"""A folder name that is free now. A package that was already loaded cannot be deleted on Windows, so a numbered
	sibling is used instead; libLoader picks the newest finished install and cleanStale removes the rest later."""
	candidate = os.path.join(folder, distribution)
	number = 1
	while os.path.exists(candidate):
		# A folder of this name that this add-on did not install belongs to another add-on: it is never replaced.
		if libLoader.hasMarker(candidate):
			dataFolder.removeTree(candidate)
			if not os.path.exists(candidate):
				break
		number += 1
		candidate = os.path.join(folder, "%s~%d" % (distribution, number))
	return candidate


def _moveIntoPlace(staging, target):
	for attempt in range(5):
		try:
			os.replace(staging, target)
			return
		except OSError:
			if attempt == 4:
				raise
			time.sleep(0.4)


class _EitherEvent:
	"""Reads as set when any of the events is set; lets one failure stop the downloads that run beside it."""

	def __init__(self, *events):
		self._events = events

	def is_set(self):
		return any(event.is_set() for event in self._events)


def _archivePath(folder, item):
	return os.path.join(folder, item["filename"] + ".part")


def _fetchWheel(distribution, versions, wheels, folder, cancelEvent, onFraction):
	"""Finds and downloads one wheel; returns (item, archive). A partial file is removed when it fails."""
	if cancelEvent.is_set():
		raise SetupError(CANCELLED)
	item = wheels.get(distribution) or findWheel(distribution, versions)
	archive = _archivePath(folder, item)
	started = time.monotonic()
	try:
		_download(item["url"], archive, cancelEvent, onFraction)
	except BaseException:
		if os.path.exists(archive):
			os.remove(archive)
		raise
	seconds = time.monotonic() - started
	size = os.path.getsize(archive)
	logHandler.log.info("ThaiOCRPerfectMaker: downloaded %s, %.1f MB in %.0f s" % (item["filename"], size / 1048576.0, seconds))
	return item, archive


def _installOne(distribution, item, folder, cancelEvent, onFraction, setId="", downloaded=False):
	archive = _archivePath(folder, item)
	staging = os.path.join(folder, distribution + ".tmp")
	try:
		if not downloaded:
			_download(item["url"], archive, cancelEvent, onFraction)
		if _digest(archive) != item.get("digests", {}).get("sha256"):
			raise SetupError(CORRUPT, distribution)
		dataFolder.removeTree(staging)
		started = time.monotonic()
		try:
			_extract(archive, staging)
			libLoader.writeMarker(staging, setId)
			target = _freeTarget(folder, distribution)
			_moveIntoPlace(staging, target)
		except (OSError, zipfile.BadZipFile) as error:
			raise SetupError(EXTRACT, str(error))
		logHandler.log.info("ThaiOCRPerfectMaker: installed %s into %s, unpacked in %.0f s" % (item["filename"], target, time.monotonic() - started))
	finally:
		dataFolder.removeTree(staging)
		if os.path.exists(archive):
			os.remove(archive)


def pendingLibraries(extraModules=()):
	libLoader.registerPaths()
	needed = set(libLoader.missingModules()) | set(extraModules)
	return [entry for entry in LIBRARIES if entry[1] in needed]


_installLock = threading.Lock()
_progress = None


def setupNeeded():
	"""True when the model or any package is missing or unusable. May import packages, so not for the main thread."""
	return bool(libLoader.missingModels() or libLoader.missingModules() or libLoader.brokenModules())


def isFirstInstall():
	"""True when no model file and no package of this add-on is installed yet, so the whole download is ahead.
	Reads the disk only."""
	if any(os.path.isfile(libLoader.modelPath(name)) for name in libLoader.MODEL_FILES):
		return False
	return not any(libLoader.hasMarker(folder) for folder in libLoader._packageFolders()[0])


def installMissing(cancelEvent, report):
	"""Download what is missing; report(index, total, name, fraction) is called from this thread. Raises SetupError.

	Only one download runs at a time. A second caller (for example an OCR job started while the background setup is
	still running) waits for it, mirrors its progress, and then finds nothing left to do.
	"""
	global _progress
	while not _installLock.acquire(timeout=0.2):
		if cancelEvent.is_set():
			raise SetupError(CANCELLED)
		state = _progress
		if state:
			report(*state)

	def publish(*state):
		global _progress
		_progress = state
		report(*state)

	try:
		_progress = None
		logHandler.log.info("ThaiOCRPerfectMaker: checking components in %s" % libLoader.librariesDir())
		_installLocked(cancelEvent, publish)
		logHandler.log.info("ThaiOCRPerfectMaker: components are ready")
	finally:
		_progress = None
		_installLock.release()


# A package that was installed this recently and still cannot be imported is not downloaded again: the cause is
# elsewhere (for example a missing dependency) and another copy would only repeat the failure.
REINSTALL_AFTER = 3600


def _libraryPlan():
	broken = libLoader.brokenModules()
	missing = set(libLoader.missingModules())
	plan = []
	for entry in pendingLibraries(broken):
		age = libLoader.installAge(entry[0])
		if entry[1] not in missing and age is not None and age < REINSTALL_AFTER:
			logHandler.log.warning("ThaiOCRPerfectMaker: %s was installed %d s ago and still fails to import; not downloading it again" % (entry[0], age))
			continue
		plan.append(entry)
	return plan


def _chooseSet(distributions, installedId):
	"""(set id, {distribution: wheel}) for the first package set whose wheels all exist for this Python."""
	failure = SetupError(UNSUPPORTED, ", ".join(distributions))
	shared = libLoader.sharedVersion("numpy")
	for setId, versions in PACKAGE_SETS:
		if installedId and setId != installedId:
			continue
		if not installedId and shared and versions["numpy"].split(".")[0] != shared.split(".")[0]:
			# NumPy of another add-on is in use: the packages that are still missing must match its major version.
			continue
		try:
			return setId, {name: findWheel(name, (versions[name],)) for name in distributions}
		except SetupError as error:
			if error.code != UNSUPPORTED:
				raise
			failure = error
	raise failure


def _installLocked(cancelEvent, report):
	plan = _libraryPlan()
	modelCount = len(libLoader.MODEL_FILES) if libLoader.missingModels() else 0
	total = modelCount + len(plan)
	logHandler.log.info("ThaiOCRPerfectMaker: %d model files and %d packages to download" % (modelCount, len(plan)))
	if modelCount:
		installModels(cancelEvent, report, 1, total)
	if not plan:
		return
	folder = libLoader.packagesDir()
	os.makedirs(folder, exist_ok=True)
	libLoader.cleanStale()
	loadedNow = [entry for entry in plan if entry[1] in sys.modules]
	setId, wheels = "", {}
	bound = [entry[0] for entry in plan if entry[0] in libLoader.SET_BOUND]
	if bound:
		setId, wheels = _chooseSet(bound, libLoader.installedSet())
		logHandler.log.info("ThaiOCRPerfectMaker: using package set %s" % setId)
	positions = {entry[0]: position for position, entry in enumerate(plan, modelCount + 1)}
	stop = threading.Event()
	either = _EitherEvent(cancelEvent, stop)
	consumed = set()
	futures = {}
	pool = concurrent.futures.ThreadPoolExecutor(max_workers=PARALLEL_DOWNLOADS, thread_name_prefix="ThaiOCRPerfectMaker-download")
	try:
		for distribution, module, versions in plan:
			futures[distribution] = pool.submit(
				_fetchWheel, distribution, versions, wheels, folder, either,
				lambda fraction, name=distribution: report(positions[name], total, name, fraction),
			)
		for distribution, module, versions in plan:
			position = positions[distribution]
			report(position, total, distribution, 0.0)
			item, archive = futures[distribution].result()
			consumed.add(distribution)
			_installOne(
				distribution, item, folder, cancelEvent,
				lambda fraction, position=position, name=distribution: report(position, total, name, fraction),
				setId if distribution in libLoader.SET_BOUND else "",
				downloaded=True,
			)
			libLoader.registerPaths()
			if not libLoader.moduleAvailable(module):
				raise SetupError(EXTRACT, distribution)
	finally:
		stop.set()
		pool.shutdown(wait=True, cancel_futures=True)
		for distribution, future in futures.items():
			if distribution not in consumed and not future.cancelled() and future.exception() is None:
				leftover = future.result()[1]
				if os.path.exists(leftover):
					os.remove(leftover)
	if loadedNow:
		# A package that this NVDA session has already loaded cannot be swapped for the new copy; a restart picks it up.
		raise SetupError(RESTART, ", ".join(entry[0] for entry in loadedNow))


def _hubUrl(name):
	return HUB % (libLoader.MODEL_REPO, libLoader.MODEL_REVISION, name)


def _isHubHost(url):
	host = urllib.parse.urlsplit(url).hostname or ""
	return urllib.parse.urlsplit(url).scheme == "https" and any(host == known or host.endswith("." + known) for known in HUB_HOSTS)


def _fetchHub(name, destination, cancelEvent, onFraction):
	"""Download one repository file. A partial file from an earlier attempt is continued."""
	url = _hubUrl(name)
	os.makedirs(os.path.dirname(destination), exist_ok=True)
	part = destination + ".part"
	done = os.path.getsize(part) if os.path.exists(part) else 0
	headers = {"User-Agent": USER_AGENT}
	if done:
		headers["Range"] = "bytes=%d-" % done
	try:
		response = urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60)
	except urllib.error.HTTPError as error:
		if error.code == 416 and done:
			dataFolder.removeFile(part)
			return _fetchHub(name, destination, cancelEvent, onFraction)
		raise SetupError(OFFLINE, "%s: HTTP %d" % (name, error.code))
	except (OSError, http.client.HTTPException) as error:
		raise SetupError(OFFLINE, "%s: %s" % (name, error))
	try:
		with response:
			if not _isHubHost(response.geturl()):
				raise SetupError(CORRUPT, "unexpected download address")
			resumed = response.status == 206
			offset = done if resumed else 0
			length = int(response.headers.get("Content-Length") or 0)
			total = offset + length if length else 0
			received = offset
			with open(part, "ab" if resumed else "wb") as output:
				while True:
					if cancelEvent.is_set():
						raise SetupError(CANCELLED)
					block = response.read(CHUNK)
					if not block:
						break
					output.write(block)
					received += len(block)
					if total:
						onFraction(min(received / total, 1.0))
	except (OSError, http.client.HTTPException) as error:
		raise SetupError(OFFLINE, "%s: %s" % (name, error))
	if total and received != total:
		raise SetupError(OFFLINE, "%s: incomplete download" % name)
	os.replace(part, destination)


def _parseChecksums(path):
	found = {}
	with open(path, encoding="utf-8") as listing:
		for line in listing:
			parts = line.split(None, 1)
			if len(parts) == 2:
				found[parts[1].strip().lstrip("*").removeprefix("./")] = parts[0].lower()
	return found


def installModels(cancelEvent, report, firstIndex, total):
	"""Fetch every model file that is absent or fails its checksum; report(index, total, name, fraction)."""
	folder = libLoader.modelDir()
	os.makedirs(folder, exist_ok=True)
	listing = os.path.join(folder, CHECKSUMS)
	_fetchHub(CHECKSUMS, listing, cancelEvent, lambda fraction: None)
	try:
		expected = _parseChecksums(listing)
	except (OSError, ValueError):
		raise SetupError(CORRUPT, CHECKSUMS)
	for offset, name in enumerate(libLoader.MODEL_FILES):
		index = firstIndex + offset
		target = libLoader.modelPath(name)
		wanted = expected.get(name)
		if wanted is None and name.endswith(".py"):
			# Code that NVDA will execute is never accepted without a published checksum.
			raise SetupError(CORRUPT, "no checksum for %s" % name)
		if os.path.isfile(target) and wanted and _digest(target) == wanted:
			continue
		report(index, total, name, 0.0)
		_fetchHub(name, target, cancelEvent, lambda fraction, index=index, name=name: report(index, total, name, fraction))
		if wanted and _digest(target) != wanted:
			dataFolder.removeFile(target)
			raise SetupError(CORRUPT, name)
	with open(os.path.join(folder, "revision.tag"), "w", encoding="utf-8") as tagFile:
		tagFile.write(libLoader.MODEL_REVISION)
