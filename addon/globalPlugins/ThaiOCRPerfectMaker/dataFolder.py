# dataFolder.py

import os
import re
import shutil

import globalVars
import logHandler

FOLDER_NAME = "ThaiOCRPerfectMaker"
LEGACY_FOLDER_NAME = "ThaiOCR"
_checkedLegacy = False


def dataDir():
	"""Folder for settings, downloaded components, user words and results. It is outside the add-on so updates keep it.
	The folder of the earlier ThaiOCR releases is renamed to the new one the first time it is needed."""
	global _checkedLegacy
	root = os.path.join(globalVars.appArgs.configPath, "ChaiChaimee")
	path = os.path.join(root, FOLDER_NAME)
	if not _checkedLegacy:
		_checkedLegacy = True
		legacy = os.path.join(root, LEGACY_FOLDER_NAME)
		if os.path.isdir(legacy) and not os.path.exists(path):
			try:
				os.replace(legacy, path)
				logHandler.log.info("ThaiOCRPerfectMaker: moved the data folder of the earlier ThaiOCR release")
			except OSError:
				logHandler.log.warning("ThaiOCRPerfectMaker: could not move the earlier data folder", exc_info=True)
	return path


_libraryNames = set()
_PLATFORM_FOLDER = re.compile(r"^cp\d+_", re.IGNORECASE)


def registerLibraryNames(names):
	"""Names of the components of this add-on in the shared library folder; libLoader lists them."""
	_libraryNames.update(name.lower() for name in names)


def libraryBaseName(entry):
	"""Component a folder of the shared library folder belongs to: numpy~2 and numpy.tmp both belong to numpy."""
	name = entry.split("~", 1)[0]
	return name[:-4] if name.endswith(".tmp") else name


def sharedBinDir():
	"""Library folder of all add-ons by ChaiChaimee (ffmpeg, yt-dlp, numpy, the OCR models), next to the data folders."""
	return os.path.join(globalVars.appArgs.configPath, "ChaiChaimee", "bin")


def _inside(root, path):
	root = os.path.normcase(os.path.realpath(root))
	target = os.path.normcase(os.path.realpath(path))
	if target == root or not target.startswith(root + os.sep):
		return None
	return target[len(root) + 1:]


def isOwnedPath(path):
	"""True for a path strictly inside the add-on data folder, or inside a folder of this add-on's own components in the
	shared library folder. The data folder, the shared library folder and the files of the other add-ons never qualify."""
	if not path:
		return False
	if _inside(dataDir(), path) is not None:
		return True
	relative = _inside(sharedBinDir(), path)
	if relative is None:
		return False
	parts = relative.split(os.sep)
	if _PLATFORM_FOLDER.match(parts[0]) and len(parts) > 1:
		# 64-bit NVDA keeps its packages in a folder named after its Python and platform.
		parts = parts[1:]
	return libraryBaseName(parts[0]).lower() in _libraryNames


def removeTree(path):
	if not isOwnedPath(path):
		logHandler.log.warning("ThaiOCRPerfectMaker: refused to delete a folder that is not its own: %s" % path)
		return False
	if os.path.isdir(path):
		shutil.rmtree(path, ignore_errors=True)
	return True


def removeFile(path):
	if not isOwnedPath(path):
		logHandler.log.warning("ThaiOCRPerfectMaker: refused to delete a file that is not its own: %s" % path)
		return False
	if os.path.isfile(path):
		os.remove(path)
	return True
