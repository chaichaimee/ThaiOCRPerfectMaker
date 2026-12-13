# dictionary.py

# Thai word list used to judge recognized text. The bundled list is thaiDic.txt (one word per line, sorted); words the
# user adds are kept in a separate file in the data folder so reinstalling the add-on never loses them.

import os
import re

import logHandler

from . import dataFolder

BUNDLED_NAME = "thaiDic.txt"
USER_NAME = "dictionary.txt"
LEGACY_USER_NAME = "userWords.txt"

_THAI_RUN = re.compile("[\u0e01-\u0e4e]+")
# A Latin letter glued to Thai letters is almost always a misread Thai letter.
_GLUED_LATIN = re.compile("(?<=[\u0e01-\u0e4e])[A-Za-z]|[A-Za-z](?=[\u0e01-\u0e4e])")
_VOWELS = "\u0e36\u0e37\u0e35"
_LEADING_VOWELS = "\u0e40\u0e41\u0e42\u0e43\u0e44"

_words = set()
_userWords = set()
_userKnown = set()
_longest = 0
revision = 0
_loaded = False


def sortKey(word):
	"""Thai dictionary order: words are grouped by their first consonant. Inside a group the words that start with that
	consonant come first, in code point order (\u0e01\u0e01, \u0e01\u0e2d\u0e07, \u0e01\u0e30), and the words that start with a leading vowel
	follow, ordered by that vowel and then by the rest (\u0e40\u0e01\u0e40\u0e23, \u0e42\u0e01\u0e07). Words without a Thai consonant come last.
	"""
	text = word.strip()
	leading = ""
	body = text
	if text and text[0] in _LEADING_VOWELS:
		leading = text[0]
		body = text[1:]
	if not body or not "\u0e01" <= body[0] <= "\u0e2e":
		return (1, text, 0, "", "")
	return (0, body[0], 1 if leading else 0, leading, body[1:])


def bundledPath():
	return os.path.join(os.path.dirname(os.path.abspath(__file__)), BUNDLED_NAME)


def userPath():
	return os.path.join(dataFolder.dataDir(), USER_NAME)


def _readWordFile(path):
	try:
		with open(path, encoding="utf-8-sig") as wordFile:
			return [line.strip() for line in wordFile if line.strip()]
	except FileNotFoundError:
		return []
	except OSError:
		logHandler.log.warning("ThaiOCRPerfectMaker: could not read the word list %s" % path, exc_info=True)
		return []


def _renameLegacyFile():
	legacy = os.path.join(dataFolder.dataDir(), LEGACY_USER_NAME)
	if os.path.isfile(legacy) and not os.path.exists(userPath()):
		try:
			os.replace(legacy, userPath())
		except OSError:
			logHandler.log.debugWarning("ThaiOCRPerfectMaker: could not rename the earlier word list", exc_info=True)


def load(force=False):
	"""Reads the bundled and the user word list once. Single letters are not words: they would make any text look valid."""
	global _words, _userWords, _userKnown, _longest, _loaded, revision
	if _loaded and not force:
		return
	_renameLegacyFile()
	found = set()
	own = set()
	listed = set()
	for path in (bundledPath(), userPath()):
		for word in _readWordFile(path):
			if path != bundledPath():
				listed.add(word)
			if len(word) >= 2 and " " not in word:
				found.add(word)
				if path != bundledPath():
					own.add(word)
	_words = found
	_userWords = own
	_userKnown = listed
	revision += 1
	_longest = max((len(word) for word in found), default=0)
	_loaded = True


def allWords():
	"""Every entry of thaiDic.txt and of the user dictionary that has at least two letters."""
	load()
	return _words


def isAvailable():
	load()
	return bool(_words)


def _runCost(run):
	"""(unknown letters, per position flag list) of the cheapest split of a Thai run into known words."""
	size = len(run)
	infinity = size + 1
	best = [0] + [infinity] * size
	choice = [None] * (size + 1)
	for start in range(size):
		cost = best[start]
		if cost + 1 < best[start + 1]:
			best[start + 1] = cost + 1
			choice[start + 1] = (start, False)
		for length in range(2, min(_longest, size - start) + 1):
			if run[start:start + length] in _words and cost < best[start + length]:
				best[start + length] = cost
				choice[start + length] = (start, True)
	flags = [False] * size
	position = size
	while position > 0:
		start, known = choice[position]
		if not known:
			flags[start] = True
		position = start
	return best[size], flags


def unknownCount(text):
	"""Number of Thai letters that could not be explained by dictionary words."""
	load()
	if not _words:
		return 0
	return sum(_runCost(run)[0] for run in _THAI_RUN.findall(text)) + len(_GLUED_LATIN.findall(text))


def _runScore(run):
	"""(unknown letters, words) of the split of a Thai run that has the fewest unknown letters, then the fewest words."""
	size = len(run)
	worst = (size + 1, size + 1)
	best = [(0, 0)] + [worst] * size
	for start in range(size):
		cost = best[start]
		single = (cost[0] + 1, cost[1] + 1)
		if single < best[start + 1]:
			best[start + 1] = single
		for length in range(2, min(_longest, size - start) + 1):
			if run[start:start + length] in _words:
				candidate = (cost[0], cost[1] + 1)
				if candidate < best[start + length]:
					best[start + length] = candidate
	return best[size]


def segmentScore(text):
	"""(unknown letters, word count): lower is better. A spelling that forms one longer word beats one that needs two."""
	load()
	if not _words:
		return (0, 0)
	unknown = words = 0
	for run in _THAI_RUN.findall(text):
		runUnknown, runWords = _runScore(run)
		unknown += runUnknown
		words += runWords
	return (unknown + len(_GLUED_LATIN.findall(text)), words)


def isUserWord(word):
	"""True when the user added the word, even a single letter or an abbreviation that is never used to split text."""
	load()
	return word in _userKnown


def isWord(word):
	"""True when the word is an entry of thaiDic.txt or of the user dictionary."""
	load()
	return word in _words


def segments(text):
	"""[(start, end, known)] that cover every Thai run of text; consecutive unknown letters are one segment."""
	load()
	result = []
	if not _words:
		return result
	for run in _THAI_RUN.finditer(text):
		chunk = run.group()
		size = len(chunk)
		best = [(0, 0)] + [(size + 1, size + 1)] * size
		back = [None] * (size + 1)
		for start in range(size):
			cost = best[start]
			single = (cost[0] + 1, cost[1] + 1)
			if single < best[start + 1]:
				best[start + 1] = single
				back[start + 1] = (start, False)
			for length in range(2, min(_longest, size - start) + 1):
				if chunk[start:start + length] in _words:
					candidate = (cost[0], cost[1] + 1)
					if candidate < best[start + length]:
						best[start + length] = candidate
						back[start + length] = (start, True)
		pieces = []
		position = size
		while position > 0:
			start, known = back[position]
			pieces.append((start, position, known))
			position = start
		merged = []
		for start, end, known in reversed(pieces):
			if not known and merged and not merged[-1][2]:
				merged[-1] = (merged[-1][0], end, False)
			else:
				merged.append((start, end, known))
		result.extend((run.start() + start, run.start() + end, known) for start, end, known in merged)
	return result


_COMBINING = re.compile("[\u0e31\u0e34-\u0e3a\u0e47-\u0e4e]")
_COMBINING_PENALTY = 25
_UNKNOWN_COST = 30


def _pieceCost(length):
	"""Cost of a known piece of this many letters (tone marks and vowels above and below do not count): short pieces are easy to find by chance, so they cost most."""
	return 14 if length <= 2 else 3 if length == 3 else 1


def scanSegments(text):
	"""Like segments, but a split into a few long words beats a split that needs more unknown letters only by a few short words.

	segments counts unknown letters first, which lets a damaged word fall apart into short real words (a word of six letters
	becomes four pieces and one unknown letter). The spelling check wants the damage found where it really is.
	"""
	load()
	result = []
	if not _words:
		return result
	for run in _THAI_RUN.finditer(text):
		chunk = run.group()
		size = len(chunk)
		best = [0] + [100 * size] * size
		back = [None] * (size + 1)
		for start in range(size):
			cost = best[start]
			unknownCost = _UNKNOWN_COST + (_COMBINING_PENALTY if _COMBINING.match(chunk[start]) else 0)
			if cost + unknownCost < best[start + 1]:
				best[start + 1] = cost + unknownCost
				back[start + 1] = (start, False)
			for length in range(2, min(_longest, size - start) + 1):
				if chunk[start:start + length] in _words:
					candidate = cost + _pieceCost(length - len(_COMBINING.findall(chunk[start:start + length])))
					if candidate < best[start + length]:
						best[start + length] = candidate
						back[start + length] = (start, True)
		pieces = []
		position = size
		while position > 0:
			start, known = back[position]
			pieces.append((start, position, known))
			position = start
		merged = []
		for start, end, known in reversed(pieces):
			if not known and merged and not merged[-1][2]:
				merged[-1] = (merged[-1][0], end, False)
			else:
				merged.append((start, end, known))
		result.extend((run.start() + start, run.start() + end, known) for start, end, known in merged)
	return result


def repairVowels(text):
	"""Where a vowel that is easily confused (sara ue, uee, ii) is the only difference between the text and a word the
	user added to the dictionary, the word is put in. Only the user's own words are used: the bundled list is too
	large to trust for this, because it splits almost any text into short words."""
	load()
	if not _userWords:
		return text
	words = sorted((word for word in _userWords if len(word) >= 3 and any(vowel in word for vowel in _VOWELS)), key=len, reverse=True)
	if not words:
		return text
	chars = list(text)
	for position, char in enumerate(chars):
		if char not in _VOWELS:
			continue
		for word in words:
			fixed = False
			for offset, wanted in enumerate(word):
				if wanted == char or wanted not in _VOWELS:
					continue
				start = position - offset
				if start < 0 or start + len(word) > len(chars):
					continue
				if all(chars[start + index] == letter for index, letter in enumerate(word) if index != offset):
					chars[position] = wanted
					fixed = True
					break
			if fixed:
				break
	return "".join(chars)


def addWords(candidates, keepKnown=False):
	"""Adds words to the user list, kept in Thai dictionary order and without duplicates. Returns (added, alreadyKnown, ignored).

	A word of the bundled list is skipped unless keepKnown is set; the spelling error window sets it so that a correct
	but rare word is remembered and no longer listed.
	"""
	load()
	cleaned = []
	for candidate in candidates:
		word = " ".join(candidate.split())
		cleaned.append(word)
	added, known, ignored = [], 0, 0
	userWords = set(_readWordFile(userPath()))
	for word in cleaned:
		if not word or not _THAI_RUN.search(word):
			ignored += 1
		elif word in userWords or (word in _words and not keepKnown):
			known += 1
		else:
			userWords.add(word)
			added.append(word)
	if added:
		path = userPath()
		os.makedirs(os.path.dirname(path), exist_ok=True)
		temporaryPath = path + ".part"
		with open(temporaryPath, "w", encoding="utf-8", newline="\n") as wordFile:
			wordFile.write("\n".join(sorted(userWords, key=sortKey)) + "\n")
		os.replace(temporaryPath, path)
		load(force=True)
	return len(added), known, ignored
