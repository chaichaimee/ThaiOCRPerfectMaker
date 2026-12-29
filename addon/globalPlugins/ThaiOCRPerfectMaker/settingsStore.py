# settingsStore.py

import json
import os

import logHandler

from . import dataFolder

SETTINGS_FILE_NAME = "settings.json"

OUTPUT_FORMATS = ("txt", "docx")
PAGE_LAYOUTS = ("auto", "single")
ENHANCE_MODES = ("off", "auto", "always")
ACCURACY_MODES = ("fast", "balanced", "best", "maximum")
PAGE_MODES = ("all", "range", "list")
CUT_MODES = ("range", "list")
INDENT_STYLES = ("spaces", "tab")
CUT_RESULTS = ("keep", "remove")
_MAX_LISTED_PAGES = 5000

DEFAULTS = {
	"outputFormat": "txt",
	"keepLayout": False,
	"addPageNumbers": True,
	"keepLineBreaks": True,
	"blankLinesBetweenParagraphs": False,
	"cleanPunctuation": True,
	"removeRunningText": False,
	"pageLayout": "auto",
	"enhanceImage": "auto",
	"accuracy": "maximum",
	"markIndents": True,
	"indentStyle": "spaces",
	"dpi": 200,
	"pageMode": "all",
	"pageFrom": "",
	"pageTo": "",
	"pageList": "",
	"keepPageNumbers": False,
	"resultFolder": "",
	"resultName": "{filename}",
	"autoOpen": False,
	"useRec2": False,
	"threads": 1,
	"lastFolder": "",
	"convertFootnotes": True,
	"fixVowels": True,
	"useDictionary": True,
	"cutMode": "range",
	"cutResult": "keep",
	"cutFrom": "",
	"cutTo": "",
	"cutList": "",
}

_INT_LIMITS = {"dpi": (100, 400), "threads": (1, 4)}
_CHOICES = {"outputFormat": OUTPUT_FORMATS, "pageLayout": PAGE_LAYOUTS, "enhanceImage": ENHANCE_MODES, "accuracy": ACCURACY_MODES, "pageMode": PAGE_MODES, "cutMode": CUT_MODES, "cutResult": CUT_RESULTS, "indentStyle": INDENT_STYLES}
_LEGACY_SECTION = "thaiOCR"
_LEGACY_KEYS = ("addPageNumbers", "keepLineBreaks", "dpi", "resultFolder", "autoOpen", "useRec2", "threads", "lastFolder")


def settingsDir():
	return dataFolder.dataDir()


def settingsPath():
	return os.path.join(settingsDir(), SETTINGS_FILE_NAME)


def _cleanPageNumber(value):
	text = str(value).strip() if value is not None else ""
	if not text.isdigit() or int(text) < 1:
		return ""
	return str(int(text))


def _validated(raw):
	values = dict(DEFAULTS)
	if not isinstance(raw, dict):
		return values
	if raw.get("usePageRange") is True and "pageMode" not in raw:
		raw = dict(raw, pageMode="range")
	for key, default in DEFAULTS.items():
		if key not in raw:
			continue
		value = raw[key]
		if key in ("pageFrom", "pageTo", "cutFrom", "cutTo"):
			values[key] = _cleanPageNumber(value)
		elif key in ("pageList", "cutList"):
			if isinstance(value, str):
				values[key] = value.strip()
		elif isinstance(default, bool):
			if isinstance(value, bool):
				values[key] = value
		elif key in _INT_LIMITS:
			if isinstance(value, int) and not isinstance(value, bool):
				low, high = _INT_LIMITS[key]
				values[key] = max(low, min(high, value))
		elif key in _CHOICES:
			if value in _CHOICES[key]:
				values[key] = value
		elif isinstance(value, str):
			values[key] = value
	if not values["resultName"].strip():
		values["resultName"] = DEFAULTS["resultName"]
	return values


def _legacyValues():
	"""Settings kept in nvda.ini by earlier releases; read once when no settings file exists yet."""
	try:
		import config

		section = config.conf.profiles[0].get(_LEGACY_SECTION)
	except (AttributeError, KeyError, TypeError, IndexError):
		return {}
	if not section:
		return {}
	found = {}
	for key in _LEGACY_KEYS:
		try:
			found[key] = section[key]
		except (KeyError, TypeError):
			continue
	for key in ("dpi", "threads"):
		if key in found:
			try:
				found[key] = int(found[key])
			except (TypeError, ValueError):
				del found[key]
	for key in ("addPageNumbers", "keepLineBreaks", "autoOpen", "useRec2"):
		if key in found and not isinstance(found[key], bool):
			found[key] = str(found[key]).lower() == "true"
	return found


def load():
	path = settingsPath()
	if not os.path.isfile(path):
		return _validated(_legacyValues())
	try:
		with open(path, encoding="utf-8") as settingsFile:
			return _validated(json.load(settingsFile))
	except (OSError, ValueError):
		logHandler.log.warning("ThaiOCRPerfectMaker: settings file %s is unreadable, using defaults" % path, exc_info=True)
		try:
			os.replace(path, path + ".bad")
		except OSError:
			logHandler.log.debugWarning("ThaiOCRPerfectMaker: could not set aside the unreadable settings file", exc_info=True)
		return dict(DEFAULTS)


def save(values):
	"""Writes the complete settings; returns False when the file could not be written."""
	merged = _validated(values)
	path = settingsPath()
	temporaryPath = path + ".part"
	try:
		os.makedirs(os.path.dirname(path), exist_ok=True)
		with open(temporaryPath, "w", encoding="utf-8", newline="\n") as settingsFile:
			json.dump(merged, settingsFile, ensure_ascii=False, indent=2, sort_keys=True)
		os.replace(temporaryPath, path)
	except OSError:
		logHandler.log.error("ThaiOCRPerfectMaker: could not save settings to %s" % path, exc_info=True)
		return False
	return True


def update(**changes):
	values = load()
	values.update(changes)
	return save(values)


_LIST_SEPARATORS = ",;\u0e2f \t\r\n"


def parsePageList(text):
	"""Page numbers from text such as "5, 10, 15" or "3, 8-12" -> ascending list without duplicates, or None when the
	text holds anything else or nothing at all."""
	pages = set()
	token = ""
	for char in text + ",":
		if char not in _LIST_SEPARATORS:
			token += char
			continue
		if not token:
			continue
		first, dash, last = token.partition("-")
		if not (first.isascii() and first.isdigit() and (not dash or (last.isascii() and last.isdigit()))):
			return None
		start = int(first)
		end = int(last) if dash else start
		if start < 1 or end < start or end - start >= _MAX_LISTED_PAGES:
			return None
		pages.update(range(start, end + 1))
		if len(pages) > _MAX_LISTED_PAGES:
			return None
		token = ""
	return sorted(pages) or None


def pageNumber(value):
	"""Page number stored as text -> int, or None when empty."""
	text = _cleanPageNumber(value)
	return int(text) if text else None
