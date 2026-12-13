# libLoader.py

# The OpenThai runtime (downloaded to ChaiChaimee\\bin\\<repo>\\runtime\\line_engine.py) imports packages that are
# neither part of NVDA's frozen interpreter nor shipped with this add-on:
#   numpy, cv2 (OpenCV), pyclipper  - image arrays, line detection post-processing
#   onnxruntime or openvino         - model inference (the runtime picks whichever imports)
#   pypdfium2                       - PDF rendering (the wheel carries pdfium.dll of the matching bitness)
# They are native extensions, so they must match NVDA's Python and bitness. libInstaller downloads the matching
# wheels from PyPI on first use, and the model files from Hugging Face, into ChaiChaimee\\bin, the library folder that
# the add-ons of ChaiChaimee share (ffmpeg and yt-dlp live there too).
# Wheels unpacked by hand into lib\\x64 or lib\\x86 inside the add-on are used too, for fully offline installs.
# Alternative if downloading is not acceptable: run the recognizer in a separate helper executable
# started with subprocess, so nothing native is imported into NVDA.

import importlib
import importlib.util
import os
import re
import sys
import sysconfig
import time
import types

import globalVars
import logHandler

from . import dataFolder

ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
LIB_DIR = os.path.join(ADDON_DIR, "lib")
BUNDLED_DIR = os.path.join(LIB_DIR, "x64" if sys.maxsize > 2 ** 32 else "x86")

REQUIRED_MODULES = ("numpy", "cv2", "pyclipper", "pypdfium2")
INFERENCE_BACKENDS = ("onnxruntime", "openvino")
# Hugging Face repository holding the OpenThai models and their runtime code, and the revision that is trusted.
MODEL_REPO = "iapp/OpenThai2.1-OCR-Text-20261118"
MODEL_REVISION = "v2.1.4"
MODEL_FILES = (
	"det.onnx", "det.yml", "rec.onnx", "rec2.onnx", "rec_dict.txt", "config.json",
	"runtime/line_engine.py", "runtime/thai_norm.py",
)
# Settings merged over config.json when the engine is created (taken from the OCR.zip prototype for this model release).
MODEL_TUNING = {
	"det": {"unclip": 1.65},
	"rec": {
		"drop_below": 0.7,
		"junk_below": 0.78,
		"min_chars_digits": 1,
		"min_chars_digits_height": 0.62,
		"min_chars_latin": True,
	},
	"join": {"decimal_comma": True},
	"runtime": {"ort_low_memory": True},
}
_DLL_PACKAGES = ("cv2", "onnxruntime", "pypdfium2_raw")
MARKER_NAME = ".thaiocr-ok"
# Packages whose compiled parts must be built for the same NumPy generation; they are always installed as one set.
SET_BOUND = ("numpy", "opencv-python-headless", "onnxruntime", "pyclipper")
# Identifiers of the package sets this version of the add-on knows (versions are in libInstaller). An install made by
# another set id, for example by an older add-on release, is rebuilt automatically at the next start.
KNOWN_SET_IDS = ("modern-1", "legacy-1")
# Folders of the shared library folder that belong to this add-on: the packages and the model folder.
_PACKAGE_NAMES = frozenset(name.lower() for name in SET_BOUND + ("pypdfium2",) + INFERENCE_BACKENDS)
dataFolder.registerLibraryNames(_PACKAGE_NAMES)
dataFolder.registerLibraryNames((re.sub(r"[^A-Za-z0-9._-]+", "_", MODEL_REPO),))

_registeredDirs = []
_dllDirHandles = []


def pythonTag():
	major, minor = sys.version_info[:2]
	platform = sysconfig.get_platform().replace("-", "_").replace(".", "_")
	return "cp%d%d_%s" % (major, minor, platform)


def librariesDir():
	"""Library folder shared by the add-ons of ChaiChaimee. Kept outside the add-on so add-on updates leave it alone."""
	return dataFolder.sharedBinDir()


def modelDir():
	"""Downloaded model files; independent of the Python version, so they survive an NVDA upgrade."""
	return os.path.join(librariesDir(), re.sub(r"[^A-Za-z0-9._-]+", "_", MODEL_REPO))


def modelPath(name):
	return os.path.join(modelDir(), *name.split("/"))


def packagesDir():
	"""Folder of the unpacked packages, one folder per package: the shared library folder itself, for 32-bit and
	64-bit NVDA alike, next to the model folder and the tools of the other add-ons of ChaiChaimee."""
	return librariesDir()


def packageName(folderName):
	return folderName.split("~", 1)[0]


def writeMarker(folder, setId=""):
	with open(os.path.join(folder, MARKER_NAME), "w", encoding="utf-8") as marker:
		marker.write("%s|%s" % (pythonTag(), setId))


DISTRIBUTION_MODULES = {
	"numpy": "numpy",
	"opencv-python-headless": "cv2",
	"onnxruntime": "onnxruntime",
	"pyclipper": "pyclipper",
	"pypdfium2": "pypdfium2",
	"openvino": "openvino",
}


def hasMarker(folder):
	return os.path.isfile(os.path.join(folder, MARKER_NAME))


def _markerInfo(folder):
	"""(set id, modification time) of a finished install of this add-on made for this Python, else None."""
	path = os.path.join(folder, MARKER_NAME)
	try:
		with open(path, encoding="utf-8") as marker:
			tag, _separator, setId = marker.read().strip().partition("|")
		if tag != pythonTag():
			return None
		return setId, os.path.getmtime(path)
	except OSError:
		return None


def _sharedInstall(folder, name):
	"""Modification time of a package that another add-on installed in the shared folder, else None.

	It has no marker of this add-on but holds the package; it is used as it is and never changed or deleted.
	"""
	if hasMarker(folder) or folder.endswith(".tmp"):
		return None
	module = DISTRIBUTION_MODULES.get(name, name)
	if os.path.isdir(os.path.join(folder, module)) or os.path.isfile(os.path.join(folder, module + ".py")):
		return os.path.getmtime(folder)
	return None


def sharedVersion(distribution):
	"""Version of a package of the shared folder that this add-on did not install, from its dist-info, else None."""
	root = packagesDir()
	if not os.path.isdir(root):
		return None
	for entry in sorted(os.listdir(root)):
		folder = os.path.join(root, entry)
		if os.path.isdir(folder) and packageName(entry) == distribution and _sharedInstall(folder, distribution) is not None:
			for item in os.listdir(folder):
				if item.lower().startswith(distribution.replace("-", "_").lower() + "-") and item.endswith(".dist-info"):
					return item[len(distribution) + 1:-len(".dist-info")]
	return None


_strandedChecked = False


def moveStrandedPackages():
	"""Moves packages of this add-on out of a folder named after the Python and platform (bin\\cp313_win_amd64, where
	64-bit NVDA kept them in an earlier release) up into the library folder, once per session, and removes that
	folder when nothing is left in it.

	Only a folder with this add-on's finished-install marker for this very Python is moved; a folder without the
	marker belongs to another add-on and stays, and then so does the platform folder. A current copy that already
	exists in the library folder wins and the one in the platform folder is removed. Unfinished downloads of this
	add-on in the platform folder (.part files, .tmp folders) are removed.
	"""
	global _strandedChecked
	if _strandedChecked:
		return
	_strandedChecked = True
	root = librariesDir()
	old = os.path.join(root, pythonTag())
	if not os.path.isdir(old):
		return
	try:
		entries = sorted(os.listdir(old))
	except OSError:
		logHandler.log.warning("ThaiOCRPerfectMaker: could not list %s" % old, exc_info=True)
		return
	everythingMoved = True
	for entry in entries:
		source = os.path.join(old, entry)
		try:
			if os.path.isfile(source) and entry.endswith(".part"):
				os.remove(source)
				continue
			name = dataFolder.libraryBaseName(entry).lower()
			if not os.path.isdir(source) or name not in _PACKAGE_NAMES:
				everythingMoved = False
				continue
			if entry.endswith(".tmp"):
				dataFolder.removeTree(source)
				continue
			if _markerInfo(source) is None:
				everythingMoved = False
				continue
			destination = os.path.join(root, entry)
			if os.path.exists(destination):
				if _markerInfo(destination) is not None:
					dataFolder.removeTree(source)
					logHandler.log.info("ThaiOCRPerfectMaker: removed %s from %s, a copy is already in %s" % (entry, old, root))
					continue
				if not hasMarker(destination):
					# Installed by another add-on: never replaced.
					everythingMoved = False
					continue
				dataFolder.removeTree(destination)
			os.replace(source, destination)
			logHandler.log.info("ThaiOCRPerfectMaker: moved %s from %s to %s" % (entry, old, root))
		except OSError:
			everythingMoved = False
			logHandler.log.warning("ThaiOCRPerfectMaker: could not move %s out of %s; the next start tries again" % (entry, old), exc_info=True)
	if everythingMoved:
		try:
			if os.listdir(old):
				return
			# Only an empty folder, named after this Python and platform, is removed.
			os.rmdir(old)
			logHandler.log.info("ThaiOCRPerfectMaker: removed the empty folder %s" % old)
		except OSError:
			logHandler.log.warning("ThaiOCRPerfectMaker: could not remove %s" % old, exc_info=True)


def _packageFolders():
	"""(chosen, other): the install to use of every package, and every folder of this add-on that is stale.

	A package that another add-on put in the shared folder is chosen like one of this add-on and is never listed as
	stale, so add-ons that need the same library use one copy.
	"""
	moveStrandedPackages()
	root = packagesDir()
	if not os.path.isdir(root):
		return [], []
	best = {}
	others = []
	for entry in sorted(os.listdir(root)):
		folder = os.path.join(root, entry)
		if not os.path.isdir(folder) or dataFolder.libraryBaseName(entry).lower() not in _PACKAGE_NAMES:
			continue
		name = packageName(entry)
		info = _markerInfo(folder)
		if info is None:
			shared = _sharedInstall(folder, name)
			if shared is not None:
				info = (None, shared)
			elif hasMarker(folder) or folder.endswith(".tmp"):
				others.append(folder)
				continue
			else:
				continue
		elif name in SET_BOUND and info[0] not in KNOWN_SET_IDS:
			others.append(folder)
			continue
		if name in best:
			kept = best[name]
			if kept[0] >= info[1]:
				if info[0] is not None:
					others.append(folder)
				continue
			if kept[1] is not None:
				others.append(kept[2])
		best[name] = (info[1], info[0], folder)
	ids = {setId for name, (age, setId, folder) in best.items() if name in SET_BOUND and setId is not None}
	if len(ids) > 1:
		# Mixed sets cannot work together (for example NumPy 2 with a NumPy 1 build): rebuild all of them.
		for name in SET_BOUND:
			if name in best and best[name][1] is not None:
				others.append(best.pop(name)[2])
	return [item[2] for item in sorted(best.values(), key=lambda item: item[2])], others


def installedSet():
	"""Set id shared by the installed set-bound packages of this add-on, or None when there are none."""
	ids = set()
	for folder in _packageFolders()[0]:
		if packageName(os.path.basename(folder)) in SET_BOUND:
			info = _markerInfo(folder)
			if info is not None:
				ids.add(info[0])
	return ids.pop() if len(ids) == 1 else None


def installAge(distribution):
	"""Seconds since the current install of this package finished, or None when there is none or it is not ours."""
	for folder in _packageFolders()[0]:
		if packageName(os.path.basename(folder)) == distribution and hasMarker(folder):
			return time.time() - os.path.getmtime(os.path.join(folder, MARKER_NAME))
	return None


def cleanStale():
	"""Remove unfinished, superseded or mismatched folders of this add-on's packages. Nothing else in the shared library
	folder is touched. Folders that are locked because they were already loaded are left for the next start."""
	for folder in _packageFolders()[1]:
		dataFolder.removeTree(folder)


def _searchDirs():
	"""Folders to put on sys.path, first one wins: downloaded packages, hand unpacked arch folder, lib."""
	found = list(_packageFolders()[0])
	if os.path.isdir(BUNDLED_DIR):
		found.append(BUNDLED_DIR)
	if os.path.isdir(LIB_DIR):
		found.append(LIB_DIR)
	return found


def _dllFolders(base):
	folders = [base]
	for entry in os.listdir(base):
		sub = os.path.join(base, entry)
		if os.path.isdir(sub) and (entry.endswith(".libs") or entry in _DLL_PACKAGES):
			folders.append(sub)
			capi = os.path.join(sub, "capi")
			if os.path.isdir(capi):
				folders.append(capi)
	return folders


# Modules of Python's standard library that some NVDA builds leave out of their frozen interpreter, but that the
# libraries imported here need at load time. multiprocessing is imported by pypdfium2 and never used by it, so an
# empty module is enough; secrets is imported by NumPy's random generator, so secretsShim.py is loaded in its place.
_STDLIB_SHIMS = {"multiprocessing": None, "secrets": "secretsShim.py"}


def _shimMissingStdlib():
	for name, fileName in _STDLIB_SHIMS.items():
		if name in sys.modules:
			continue
		try:
			present = importlib.util.find_spec(name) is not None
		except (ImportError, ValueError):
			present = False
		if present:
			continue
		if fileName is None:
			module = types.ModuleType(name)
		else:
			spec = importlib.util.spec_from_file_location(name, os.path.join(ADDON_DIR, fileName))
			module = importlib.util.module_from_spec(spec)
			spec.loader.exec_module(module)
		sys.modules[name] = module
		logHandler.log.debug("ThaiOCRPerfectMaker: this Python has no %s module, using a small replacement" % name)


def registerPaths():
	"""Idempotent; call again after new packages were unpacked."""
	_shimMissingStdlib()
	addDllDirectory = getattr(os, "add_dll_directory", None)
	for folder in reversed(_searchDirs()):
		if folder in _registeredDirs:
			continue
		_registeredDirs.append(folder)
		sys.path.insert(0, folder)
		if addDllDirectory is None:
			continue
		for dllFolder in _dllFolders(folder):
			try:
				_dllDirHandles.append(addDllDirectory(dllFolder))
			except OSError:
				logHandler.log.debugWarning("ThaiOCRPerfectMaker: could not register DLL directory %s" % dllFolder, exc_info=True)
	importlib.invalidate_caches()


def release():
	while _dllDirHandles:
		handle = _dllDirHandles.pop()
		try:
			handle.close()
		except OSError:
			logHandler.log.debugWarning("ThaiOCRPerfectMaker: could not release DLL directory handle", exc_info=True)
	while _registeredDirs:
		folder = _registeredDirs.pop()
		while folder in sys.path:
			sys.path.remove(folder)


def _isOwn(location):
	path = os.path.normcase(os.path.abspath(location))
	return any(path.startswith(os.path.normcase(root) + os.sep) for root in _searchDirs())


def moduleAvailable(name):
	"""True only when the module resolves inside this add-on's own folders; a copy from elsewhere is not trusted."""
	spec = importlib.util.find_spec(name)
	if spec is None:
		return False
	locations = list(spec.submodule_search_locations or []) or [spec.origin or ""]
	if any(_isOwn(location) for location in locations if location):
		return True
	logHandler.log.debugWarning("ThaiOCRPerfectMaker: %s resolves outside the add-on folders (%s), so it is ignored" % (name, locations))
	return False


def _originIn(name, folder):
	spec = importlib.util.find_spec(name)
	origin = getattr(spec, "origin", None) or ""
	return os.path.normcase(origin).startswith(os.path.normcase(folder) + os.sep)


def _purge(name):
	for loaded in [key for key in sys.modules if key == name or key.startswith(name + ".")]:
		sys.modules.pop(loaded, None)


_NATIVE_POOL_VARIABLES = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")


def brokenModules():
	"""Modules that exist on the path but fail to import (wrong build, damaged files). Imports them, so worker thread only."""
	registerPaths()
	names = list(REQUIRED_MODULES)
	backend = next((name for name in INFERENCE_BACKENDS if moduleAvailable(name)), "")
	if backend:
		names.append(backend)
	limited = _limitNativePools()
	try:
		broken = _importAll(names)
	finally:
		for name in limited:
			os.environ.pop(name, None)
	return broken


def _limitNativePools():
	"""Asks the math libraries inside numpy for one thread each while they load; returns the variables it set.

	They read these variables once, when they load, and otherwise start a pool the size of the machine at normal
	priority. A variable that was already set is left as it is.
	"""
	added = [name for name in _NATIVE_POOL_VARIABLES if name not in os.environ]
	for name in added:
		os.environ[name] = "1"
	return added


def _importAll(names):
	broken = []
	for name in names:
		if not moduleAvailable(name):
			continue
		try:
			module = importlib.import_module(name)
			logHandler.log.debug("ThaiOCRPerfectMaker: %s %s imported from %s" % (name, getattr(module, "__version__", ""), getattr(module, "__file__", "")))
		except Exception as error:
			missingName = getattr(error, "name", None) if isinstance(error, ModuleNotFoundError) else None
			if missingName and missingName.split(".")[0] in sys.stdlib_module_names:
				logHandler.log.warning("ThaiOCRPerfectMaker: %s needs the standard Python module %r, which this NVDA does not include" % (name, missingName))
			logHandler.log.debugWarning("ThaiOCRPerfectMaker: %s is present but cannot be imported" % name, exc_info=True)
			_purge(name)
			broken.append(name)
	return broken


def missingModules():
	"""Names of required Python modules that cannot be found; empty means everything is installed."""
	registerPaths()
	missing = [name for name in REQUIRED_MODULES if not moduleAvailable(name)]
	if sys.maxsize <= 2 ** 32 and "pypdfium2" not in missing and _originIn("pypdfium2", LIB_DIR):
		# The pdfium.dll shipped in lib is 64-bit; 32-bit NVDA needs the 32-bit one from the downloaded wheel.
		missing.append("pypdfium2")
	if not any(moduleAvailable(name) for name in INFERENCE_BACKENDS):
		missing.append("onnxruntime")
	return missing


def missingModels():
	"""Model files that are not on disk yet; the revision marker must match too, so a new release is fetched."""
	missing = [name for name in MODEL_FILES if not os.path.isfile(modelPath(name))]
	try:
		with open(os.path.join(modelDir(), "revision.tag"), encoding="utf-8") as tagFile:
			if tagFile.read().strip() != MODEL_REVISION:
				missing.append("revision.tag")
	except OSError:
		missing.append("revision.tag")
	return missing
