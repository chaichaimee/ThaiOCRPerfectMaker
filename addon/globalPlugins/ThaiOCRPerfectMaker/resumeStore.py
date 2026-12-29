# resumeStore.py

# Progress of a long conversion, kept on disk so it can be continued later. One JSON file per source document; it holds
# the recognized lines of every finished page. Formatting is applied when the result is saved, so a resumed conversion
# only has to match the settings that change what is read.

import hashlib
import json
import os

import logHandler

from . import dataFolder

_VERSION = 1
_FOLDER = "resume"
_FINGERPRINT_FIELDS = ("outputFormat", "keepLayout", "accuracy", "dpi", "enhanceImage", "useDictionary", "useRec2", "pageFrom", "pageTo", "pageNumbers")


def _plain(value):
	if hasattr(value, "tolist"):
		return value.tolist()
	if hasattr(value, "item"):
		return value.item()
	return str(value)


def statePath(path):
	key = hashlib.sha1(os.path.abspath(path).lower().encode("utf-8")).hexdigest()[:16]
	return os.path.join(dataFolder.dataDir(), _FOLDER, key + ".json")


def _fingerprint(settings):
	return json.loads(json.dumps([getattr(settings, name) for name in _FINGERPRINT_FIELDS], default=_plain))


def _stamp(path):
	info = os.stat(path)
	return [info.st_size, int(info.st_mtime)]


def save(path, settings, selected, pages):
	"""pages: list of (number, height, lines, width, pointSize, tables). Written through a temporary file so a crash never leaves half a file."""
	target = statePath(path)
	os.makedirs(os.path.dirname(target), exist_ok=True)
	last = pages[-1] if pages else None
	state = {
		"version": _VERSION,
		"path": os.path.abspath(path),
		"stamp": _stamp(path),
		"settings": _fingerprint(settings),
		"selected": list(selected),
		"lastPage": last[0] if last else 0,
		"lastPageLineCount": len(last[2]) if last else 0,
		"pages": [
			{"number": number, "height": height, "lines": lines, "width": width, "pointSize": pointSize, "tables": tables}
			for number, height, lines, width, pointSize, tables in pages
		],
	}
	temporary = target + ".tmp"
	with open(temporary, "w", encoding="utf-8") as stateFile:
		json.dump(state, stateFile, ensure_ascii=False, default=_plain)
	os.replace(temporary, target)


def load(path, settings):
	"""The saved state when it belongs to this file and these reading settings and holds at least one page, else None."""
	try:
		with open(statePath(path), encoding="utf-8") as stateFile:
			state = json.load(stateFile)
		if state.get("version") != _VERSION or state.get("stamp") != _stamp(path):
			return None
		if state.get("settings") != _fingerprint(settings) or not state.get("pages"):
			return None
		return state
	except FileNotFoundError:
		return None
	except (OSError, ValueError, TypeError, AttributeError):
		logHandler.log.debugWarning("ThaiOCRPerfectMaker: could not use the saved progress", exc_info=True)
		return None


def clear(path):
	try:
		dataFolder.removeFile(statePath(path))
	except FileNotFoundError:
		pass
	except OSError:
		logHandler.log.debugWarning("ThaiOCRPerfectMaker: could not remove the saved progress", exc_info=True)
