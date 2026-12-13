# corrections.py

# Spellings that OCR gets wrong again and again, kept as wrong -> right pairs and applied after a conversion.
# commonErrors.txt in the add-on holds pairs that always apply. corrections.txt in the user data folder holds pairs the
# user accepted in the spelling error window, kept in Thai dictionary order; each carries a count of how often it was accepted or applied.
# Both files hold one pair per line: the wrong spelling, a tab, the right spelling (and a tab and the count).

import os

import logHandler

from . import dataFolder, dictionary

_SEED_FILE = "commonErrors.txt"
_USER_FILE = "corrections.txt"
_IGNORE_FILE = "ignoredWords.txt"
_AUTO_PAIRS = ("\u0e0e\u0e0f",)
_ABBREVIATION_LETTERS = 3
# A stretch the dictionary does not know that occurs this often in a document is a name, not a typing mistake.
_NAME_COUNT = 3

_seeds = None
_user = None
_ignored = None


def _userPath():
	return os.path.join(dataFolder.dataDir(), _USER_FILE)


def _read(path):
	pairs = {}
	try:
		with open(path, encoding="utf-8-sig") as pairFile:
			for line in pairFile:
				line = line.rstrip("\r\n")
				if not line or line.startswith("#"):
					continue
				fields = line.split("\t")
				if len(fields) >= 2 and fields[0] and fields[1] and fields[0] != fields[1]:
					count = int(fields[2]) if len(fields) > 2 and fields[2].isdigit() else 1
					pairs[fields[0]] = (fields[1], count)
	except FileNotFoundError:
		pass
	except (OSError, ValueError):
		logHandler.log.debugWarning("ThaiOCRPerfectMaker: could not read %s" % path, exc_info=True)
	return pairs


def _load():
	global _seeds, _user
	if _seeds is None:
		_seeds = _read(os.path.join(os.path.dirname(__file__), _SEED_FILE))
	if _user is None:
		_user = _read(_userPath())


def _isConsonant(char):
	return "\u0e01" <= char <= "\u0e2e"


def _isThai(char):
	return "\u0e01" <= char <= "\u0e4e"


def isAbbreviation(text, start, end):
	"""True for a stretch that is an abbreviation or a lone initial, not a misspelled word.

	That is a stretch of at most three consonants next to a full stop (the abbreviations for a year of the Buddhist or
	Christian era, a school year, a director), or a single consonant with no Thai letter on either side (an initial, or the
	word for "at" a time or a place).
	"""
	span = text[start:end]
	if not span or not all(_isConsonant(char) for char in span):
		return False
	before = text[start - 1] if start > 0 else " "
	after = text[end] if end < len(text) else " "
	if len(span) == 1 and not _isThai(before) and not _isThai(after):
		return True
	if len(span) > _ABBREVIATION_LETTERS:
		return False
	if after == ".":
		return True
	return before == "." and start >= 2 and _isConsonant(text[start - 2])


def _ignorePath():
	return os.path.join(dataFolder.dataDir(), _IGNORE_FILE)


def ignoredWords():
	"""Words the user marked as correct in the spelling error window; they are never listed again, in any document."""
	global _ignored
	if _ignored is None:
		_ignored = set()
		try:
			with open(_ignorePath(), encoding="utf-8-sig") as ignoreFile:
				_ignored = set(line.strip() for line in ignoreFile if line.strip())
		except FileNotFoundError:
			pass
		except OSError:
			logHandler.log.debugWarning("ThaiOCRPerfectMaker: could not read the ignored words", exc_info=True)
	return _ignored


def ignore(word):
	"""Remembers a word as correct. The file holds one word per line, in Thai dictionary order."""
	words = ignoredWords()
	if not word or word in words:
		return
	words.add(word)
	path = _ignorePath()
	try:
		os.makedirs(os.path.dirname(path), exist_ok=True)
		temporary = path + ".part"
		with open(temporary, "w", encoding="utf-8", newline="") as ignoreFile:
			ignoreFile.write("".join("%s\r\n" % item for item in sorted(words, key=dictionary.sortKey)))
		os.replace(temporary, path)
	except OSError:
		logHandler.log.warning("ThaiOCRPerfectMaker: could not save the ignored words", exc_info=True)


def isSettled(text, start, end):
	"""True for a stretch the spelling check never lists: an abbreviation, a word of the user dictionary or an ignored word."""
	word = text[start:end]
	return isAbbreviation(text, start, end) or dictionary.isUserWord(word) or word in ignoredWords()


def reload():
	global _seeds, _user, _ignored
	_seeds = _user = _ignored = None


def learn(wrong, right):
	"""Remembers a correction the user accepted. A wrong spelling that is a dictionary word is not stored."""
	_load()
	if not wrong or wrong == right or wrong in _seeds or dictionary.isWord(wrong):
		return
	count = _user.get(wrong, ("", 0))[1] + 1
	_user[wrong] = (right, count)
	_write()


def _write():
	path = _userPath()
	try:
		os.makedirs(os.path.dirname(path), exist_ok=True)
		temporary = path + ".part"
		with open(temporary, "w", encoding="utf-8", newline="") as pairFile:
			for wrong, (right, count) in sorted(_user.items(), key=lambda item: dictionary.sortKey(item[0])):
				pairFile.write("%s\t%s\t%d\r\n" % (wrong, right, count))
		os.replace(temporary, path)
	except OSError:
		logHandler.log.warning("ThaiOCRPerfectMaker: could not save the corrections", exc_info=True)


def _unknownLetters(text):
	return sum(end - start for start, end, known in dictionary.segments(text) if not known)


def _touchesUnknown(segments, start, end):
	return any(not known and spanStart < end and start < spanEnd for spanStart, spanEnd, known in segments)


def unknownCounts(texts):
	"""How often each stretch the dictionary does not know occurs in all the texts."""
	counts = {}
	for text in texts:
		for start, end, known in dictionary.segments(text):
			if not known:
				counts[text[start:end]] = counts.get(text[start:end], 0) + 1
	return counts


def suspiciousCount(texts):
	"""How many different stretches the spelling check would still list: unknown to the dictionary, and not settled."""
	found = set()
	for text in texts:
		for start, end, known in dictionary.segments(text):
			if not known and not isSettled(text, start, end):
				found.add(text[start:end])
	return len(found)


def fixText(text, counts):
	"""text with known wrong spellings replaced and one-letter mix-ups between look-alike letters repaired.

	Pairs of commonErrors.txt apply wherever they occur, and pairs the user accepted where they touch a stretch the
	dictionary does not know; both only where the line is left with fewer unknown letters. A look-alike swap (the two letters that differ only by a small stroke; the other look-alike pairs are too common in real words to swap unasked) is made only when it
	leaves the line with fewer unknown letters by exactly one choice, and not for a stretch that is frequent in the document.
	"""
	_load()
	if not dictionary.isAvailable():
		return text
	for table, always in ((_seeds, True), (_user, False)):
		for wrong in sorted(table, key=len, reverse=True):
			if wrong not in text:
				continue
			right = table[wrong][0]
			segments = dictionary.segments(text)
			position = 0
			while True:
				index = text.find(wrong, position)
				if index < 0:
					break
				end = index + len(wrong)
				# A pair is applied only where the line then has fewer letters the dictionary cannot explain. Without that
				# test a pair whose wrong spelling is also part of a correct word damages every line that holds it.
				trial = text[:index] + right + text[end:]
				if (always or _touchesUnknown(segments, index, end)) and _unknownLetters(trial) < _unknownLetters(text):
					text = trial
					segments = dictionary.segments(text)
					position = index + len(right)
				else:
					position = end
	for start, end, known in dictionary.segments(text):
		if known or counts.get(text[start:end], 0) >= _NAME_COUNT or isSettled(text, start, end):
			continue
		before = _unknownLetters(text)
		options = set()
		for index in range(max(0, start - 1), min(len(text), end + 1)):
			for pair in _AUTO_PAIRS:
				if text[index] in pair:
					swapped = text[:index] + pair[1 - pair.index(text[index])] + text[index + 1:]
					if _unknownLetters(swapped) < before:
						options.add(swapped)
		if len(options) == 1:
			return fixText(options.pop(), counts)
	return text


def applyToPages(pages):
	"""Applies fixText to every line of every page; returns how many lines changed."""
	_load()
	if not dictionary.isAvailable():
		return 0
	texts = [line["text"] for page in pages for line in page.lines]
	counts = unknownCounts(texts)
	changed = 0
	for page in pages:
		for position, line in enumerate(page.lines):
			fixed = fixText(line["text"], counts)
			if fixed != line["text"]:
				page.lines[position] = dict(line, text=fixed)
				changed += 1
	return changed
