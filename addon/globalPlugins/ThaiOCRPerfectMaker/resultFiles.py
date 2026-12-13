# resultFiles.py

import os
import re
import time

import logHandler

from . import dataFolder

DEFAULT_NAME_TEMPLATE = "{filename}"
_INVALID_NAME_CHARS = re.compile('[<>:"/\\\\|?*\\x00-\\x1f]')
_MAX_NAME_LENGTH = 150
_RESULT_SUFFIXES = (".txt", ".docx")


class _PlaceholderMap(dict):
	def __missing__(self, key):
		return "{" + key + "}"


def fallbackFolder():
	return os.path.join(dataFolder.dataDir(), "results")


def sanitizeFileName(name):
	cleaned = _INVALID_NAME_CHARS.sub("_", name).strip(" .")
	return cleaned[:_MAX_NAME_LENGTH].rstrip(" .")


def expandNameTemplate(template, sourcePath, now=None):
	now = now or time.localtime()
	stem, ext = os.path.splitext(os.path.basename(sourcePath))
	values = _PlaceholderMap(
		filename=stem,
		ext=ext.lstrip(".").lower(),
		date=time.strftime("%Y-%m-%d", now),
		time=time.strftime("%H-%M-%S", now),
	)
	try:
		expanded = (template or DEFAULT_NAME_TEMPLATE).format_map(values)
	except (ValueError, IndexError, KeyError, AttributeError):
		expanded = DEFAULT_NAME_TEMPLATE.format_map(values)
	name = sanitizeFileName(expanded)
	for suffix in _RESULT_SUFFIXES:
		if name.lower().endswith(suffix):
			name = name[: -len(suffix)].rstrip(" .")
	return name or sanitizeFileName(stem) or "ocr_result"


def chooseOutputPath(sourcePath, folderSetting, nameTemplate, extension, now=None):
	folder = folderSetting.strip() if folderSetting else ""
	if not folder:
		folder = os.path.dirname(os.path.abspath(sourcePath))
	baseName = expandNameTemplate(nameTemplate, sourcePath, now)
	return _uniquePath(folder, baseName, extension)


def _uniquePath(folder, baseName, extension):
	candidate = os.path.join(folder, baseName + extension)
	counter = 2
	while os.path.exists(candidate) and counter < 1000:
		candidate = os.path.join(folder, "%s (%d)%s" % (baseName, counter, extension))
		counter += 1
	return candidate


def writeResult(path, content):
	"""Writes text (UTF-8 with BOM) or bytes; returns the path actually used (may differ if the folder is not writable)."""
	try:
		return _writeFile(path, content)
	except OSError:
		folder = fallbackFolder()
		stem, extension = os.path.splitext(os.path.basename(path))
		return _writeFile(_uniquePath(folder, stem, extension), content)


def _writeFile(path, content):
	os.makedirs(os.path.dirname(path), exist_ok=True)
	temporaryPath = path + ".part"
	try:
		if isinstance(content, bytes):
			with open(temporaryPath, "wb") as outputFile:
				outputFile.write(content)
		else:
			with open(temporaryPath, "w", encoding="utf-8-sig", newline="") as outputFile:
				outputFile.write(content)
		os.replace(temporaryPath, path)
	finally:
		if os.path.exists(temporaryPath):
			try:
				os.remove(temporaryPath)
			except OSError:
				logHandler.log.debugWarning("ThaiOCRPerfectMaker: could not remove temporary file", exc_info=True)
	return path
