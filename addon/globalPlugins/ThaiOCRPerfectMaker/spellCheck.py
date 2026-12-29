# spellCheck.py

# Finds suspicious Thai words in a finished .txt or .docx result, proposes corrections and writes the edits back.
# No user interface here; spellDialog.py shows the findings.

import collections
import html
import os
import re
import shutil
import sys
import zipfile

from . import corrections, dictionary

TEXT_EXTENSIONS = (".txt",)
WORD_EXTENSIONS = (".docx",)
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS + WORD_EXTENSIONS

KIND_UNKNOWN = "unknown"
KIND_JUNK = "junk"
KIND_RARE = "rare"

_PAGE_LINE = re.compile(r"^\s*Page\s+(\d+)\s*$")
_ODD_SYMBOLS = re.compile("[^\u0e00-\u0e7fA-Za-z0-9\\s.,;:!?'\"\u201c\u201d\u2018\u2019()\\[\\]{}\\-\u2013\u2014\u2026/%&+=*@#_\u0e3f\u00a0]+")
_STRAY_MARK = re.compile("(?<![\u0e01-\u0e2e\u0e30-\u0e3a\u0e47-\u0e4e])[\u0e31\u0e34-\u0e3a\u0e47-\u0e4e]+")
_THAI_ONLY = re.compile("^[\\u0e01-\\u0e4e]*$")
_TONES = "\u0e48\u0e49\u0e4a\u0e4b"
_INSERTED = _TONES + "\u0e34\u0e35\u0e36\u0e37\u0e38\u0e39\u0e31\u0e4c\u0e47"
_CONFUSED = ("\u0e14\u0e15", "\u0e0a\u0e0b", "\u0e0f\u0e0e", "\u0e16\u0e20", "\u0e1e\u0e1c", "\u0e02\u0e0a", "\u0e1a\u0e1b", "\u0e27\u0e23", "\u0e19\u0e21", "\u0e04\u0e14", "\u0e28\u0e29", "\u0e17\u0e18", "\u0e0d\u0e22")
_VOWEL_PAIRS = ("\u0e34\u0e35", "\u0e36\u0e37", "\u0e38\u0e39", "\u0e30\u0e32", "\u0e40\u0e41")
_NEIGHBOUR_REACH = 3
_NEIGHBOUR_LEAST = 2
_SHORT_CORE = 2
_WIDE_LEFT = 4
_WIDE_MAX_COUNT = 4
_WIDE_RIGHT = 3
_STARTS_WORD = "\u0e40\u0e41\u0e42\u0e43\u0e44"
_LOAN_ENDING = re.compile("\u0e40[\u0e01-\u0e2e]\u0e2d\u0e23\u0e4c$")
# Short words that stand alone in almost every sentence. A damaged word is never stretched over one of them.
_STANDALONE = frozenset(
	"\u0e09\u0e31\u0e19 \u0e40\u0e02\u0e32 \u0e40\u0e18\u0e2d \u0e1c\u0e21 \u0e40\u0e23\u0e32 \u0e04\u0e38\u0e13 \u0e21\u0e31\u0e19 \u0e41\u0e25\u0e30 \u0e17\u0e35\u0e48 \u0e02\u0e2d\u0e07 \u0e43\u0e19 \u0e01\u0e31\u0e1a \u0e41\u0e15\u0e48 \u0e01\u0e47 \u0e44\u0e21\u0e48 \u0e44\u0e14\u0e49 \u0e44\u0e1b \u0e21\u0e32 \u0e2d\u0e22\u0e39\u0e48 \u0e40\u0e1b\u0e47\u0e19 \u0e08\u0e30 \u0e43\u0e2b\u0e49 \u0e27\u0e48\u0e32 \u0e19\u0e35\u0e49 \u0e19\u0e31\u0e49\u0e19 \u0e40\u0e21\u0e37\u0e48\u0e2d \u0e16\u0e49\u0e32 \u0e2b\u0e23\u0e37\u0e2d \u0e04\u0e37\u0e2d \u0e0b\u0e36\u0e48\u0e07 \u0e41\u0e25\u0e49\u0e27 \u0e22\u0e31\u0e07 \u0e2d\u0e35\u0e01 \u0e08\u0e32\u0e01 \u0e16\u0e36\u0e07 \u0e42\u0e14\u0e22 \u0e40\u0e1e\u0e37\u0e48\u0e2d \u0e15\u0e49\u0e2d\u0e07 \u0e40\u0e04\u0e22 \u0e17\u0e31\u0e49\u0e07 \u0e40\u0e25\u0e22 \u0e14\u0e49\u0e27\u0e22 \u0e19\u0e30 \u0e04\u0e48\u0e30 \u0e04\u0e23\u0e31\u0e1a \u0e04\u0e30 \u0e41\u0e04\u0e48 \u0e40\u0e1e\u0e35\u0e22\u0e07 \u0e0b\u0e36\u0e48\u0e07 \u0e43\u0e0a\u0e48 \u0e25\u0e48\u0e30".split()
)
_MERGE_PIECES = 3
_MERGE_LETTERS = 8
_MARKS = "\u0e31\u0e34\u0e35\u0e36\u0e37\u0e38\u0e39\u0e3a\u0e47\u0e48\u0e49\u0e4a\u0e4b\u0e4c\u0e4d\u0e4e"
_CONTEXT = 4
_REPEAT_AND_ABBREVIATION = "\u0e46\u0e2f"
_MAX_SUGGESTIONS = 20
_RARE_MAX_COUNT = 2
_RARE_MIN_FREQUENT = 12
_RARE_RATIO = 10
_RARE_CONTEXT = 2
_RARE_MIN_LETTERS = 2


class Issue:
	def __init__(self, word, kind):
		self.word = word
		self.kind = kind
		self.places = []  # (paragraph index, start, end)
		self.suggestions = None
		self.context = ("", "")
		self.note = None  # (frequent spelling, how often the document uses it) for KIND_RARE
		self.typed = None  # spelling the user typed in the Edit window when it is only a hint for the listed word
		self.rewrite = False  # the places hold text (with spaces) that differs from the word: a correction must still be written

	@property
	def count(self):
		return len(self.places)


class Document:
	"""Paragraph texts of a .txt or .docx file, with the means to change them and save the file."""

	def __init__(self, path):
		self.path = path
		self.corpus = None
		self.revision = 0
		self._rare = None
		self._backedUp = False
		self.kind = os.path.splitext(path)[1].lower()
		if self.kind in WORD_EXTENSIONS:
			self._loadWord()
		else:
			self._loadText()

	def _loadText(self):
		raw = open(self.path, "rb").read()
		self._bom = raw.startswith(b"\xef\xbb\xbf")
		try:
			text = raw.decode("utf-8-sig")
			self._encoding = "utf-8"
		except UnicodeDecodeError:
			text = raw.decode("cp874", errors="replace")
			self._encoding = "cp874"
		self._newline = "\r\n" if "\r\n" in text else "\n"
		self.paragraphs = text.replace("\r\n", "\n").split("\n")

	_PARAGRAPH = re.compile(r"<w:p[ >].*?</w:p>", re.S)
	_TEXT_NODE = re.compile(r"(<w:t(?:\s[^>]*)?>)(.*?)(</w:t>)", re.S)

	def _loadWord(self):
		with zipfile.ZipFile(self.path) as archive:
			self._xml = archive.read("word/document.xml").decode("utf-8")
		self._spans = []
		self.paragraphs = []
		self._sectionPages = []
		page = 1
		for match in self._PARAGRAPH.finditer(self._xml):
			# A page starts at a page break or after a section ends.
			if "<w:pageBreakBefore/>" in match.group():
				page += 1
			self._sectionPages.append(page)
			if "<w:sectPr" in match.group():
				page += 1
			nodes = [html.unescape(node.group(2)) for node in self._TEXT_NODE.finditer(match.group())]
			self._spans.append((match.start(), match.end()))
			self.paragraphs.append("".join(nodes))
		self._runs = [
			[html.unescape(node.group(2)) for node in self._TEXT_NODE.finditer(self._xml[start:end])] for start, end in self._spans
		]

	def pageOf(self, index):
		"""The page a paragraph belongs to, from the Page N lines the OCR result holds; 0 when there are none.
		A Word result with several pages gives the number counted from its breaks."""
		sectionPages = getattr(self, "_sectionPages", None)
		if sectionPages and sectionPages[-1] > 1:
			return sectionPages[index]
		for position in range(index, -1, -1):
			match = _PAGE_LINE.match(self.paragraphs[position])
			if match:
				return int(match.group(1))
		return 0

	def applyEdits(self, edits):
		"""edits: (paragraph index, start, end, replacement). Several edits in one paragraph must not overlap."""
		grouped = {}
		for index, start, end, replacement in edits:
			grouped.setdefault(index, []).append((start, end, replacement))
		self.corpus = None
		self.revision += 1
		for index, items in grouped.items():
			for start, end, replacement in sorted(items, reverse=True):
				text = self.paragraphs[index]
				self.paragraphs[index] = text[:start] + replacement + text[end:]
				if self.kind in WORD_EXTENSIONS:
					self._editRuns(index, start, end, replacement)

	def _editRuns(self, index, start, end, replacement):
		runs = self._runs[index]
		position = 0
		inserted = False
		for number, text in enumerate(runs):
			runStart, runEnd = position, position + len(text)
			position = runEnd
			if runEnd <= start and not (runEnd == start and number == len(runs) - 1):
				continue
			if runStart >= end and inserted:
				break
			cutFrom = max(start, runStart) - runStart
			cutTo = min(end, runEnd) - runStart
			keep = text[:cutFrom] + (replacement if not inserted else "") + text[max(cutTo, cutFrom):]
			inserted = True
			runs[number] = keep
			if runEnd >= end:
				break

	def save(self, backup=True):
		self.corpus = None
		if backup and not self._backedUp:
			shutil.copy2(self.path, self.path + ".bak")
			self._backedUp = True
		temporary = self.path + ".part"
		if self.kind in WORD_EXTENSIONS:
			self._saveWord(temporary)
		else:
			text = self._newline.join(self.paragraphs)
			data = text.encode(self._encoding)
			with open(temporary, "wb") as output:
				output.write((b"\xef\xbb\xbf" if self._bom else b"") + data)
		os.replace(temporary, self.path)

	def _saveWord(self, temporary):
		pieces = []
		last = 0
		for (start, end), runs in zip(self._spans, self._runs):
			pieces.append(self._xml[last:start])
			values = iter(runs)

			def put(match):
				value = next(values)
				opening = match.group(1)
				if "xml:space" not in opening:
					opening = opening[:-1] + ' xml:space="preserve">'
				return opening + value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;") + match.group(3)

			pieces.append(self._TEXT_NODE.sub(put, self._xml[start:end]))
			last = end
		pieces.append(self._xml[last:])
		with zipfile.ZipFile(self.path) as source, zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as target:
			for item in source.infolist():
				data = source.read(item.filename)
				if item.filename == "word/document.xml":
					data = "".join(pieces).encode("utf-8")
				target.writestr(item, data)


_memo = {}
_memoRevision = [0]


def clearCache():
	_memo.clear()
	_refineMemo.clear()
	_quickMemo.clear()


def _visible(text):
	"""Letters of text that take room on the line; tone marks and the vowels above and below do not."""
	return sum(1 for char in text if char not in _MARKS)


def _isLoanEnding(text, start, end):
	"""True for the end of a loanword written with er (a leading vowel, a consonant, o ang, ro rua and the silencer)."""
	return end - start <= 3 and _LOAN_ENDING.search(text[max(0, start - 4):end]) is not None


def _windows(text, segments, start, end, first, last):
	"""(core start, narrow start, narrow end, wide start, wide end, short) of a stretch the dictionary does not know.

	A stretch that is only a lone mark starts at the consonant before it (the core). The narrow window takes the known piece on each side, so a transliterated name appears whole. A stretch of one or two
	consonants is the damaged part of a longer word: the wide window takes the known pieces around it, so the whole word
	can be repaired (a missing leading vowel, a wrong first consonant two pieces away). It is used only for words that are
	rare in the document, and never stretches over a word that stands alone in most sentences.
	"""
	coreStart = start - 1 if start > 0 and text[start] in _MARKS else start

	def usable(piece):
		word = text[piece[0]:piece[1]]
		return piece[2] and _NEIGHBOUR_LEAST <= _visible(word) <= _NEIGHBOUR_REACH and word not in _STANDALONE

	narrowStart, narrowEnd = coreStart, end
	if coreStart == start and first > 0 and segments[first - 1][1] == start and usable(segments[first - 1]):
		narrowStart = segments[first - 1][0]
	if last + 1 < len(segments) and segments[last + 1][0] == end and usable(segments[last + 1]):
		narrowEnd = segments[last + 1][1]
	wideStart, wideEnd = narrowStart, narrowEnd
	leftStart = narrowStart
	short = sum(1 for char in text[coreStart:end] if "\u0e01" <= char <= "\u0e2e") <= _SHORT_CORE
	if short:
		wideStart, wideEnd = coreStart, end
		cursor = first - 1
		if text[coreStart] not in _STARTS_WORD:
			while cursor >= 0 and segments[cursor][2] and segments[cursor][1] >= wideStart and text[segments[cursor][0]:segments[cursor][1]] not in _STANDALONE and _visible(text[segments[cursor][0]:coreStart]) <= _WIDE_LEFT:
				wideStart = segments[cursor][0]
				cursor -= 1
		leftStart = wideStart
		cursor = last + 1
		while cursor < len(segments) and segments[cursor][2] and segments[cursor][0] == wideEnd and text[segments[cursor][0]:segments[cursor][1]] not in _STANDALONE and _visible(text[end:segments[cursor][1]]) <= _WIDE_RIGHT:
			wideEnd = segments[cursor][1]
			cursor += 1
	if coreStart < start:
		# A stretch that begins with a lone mark (a silencer on its own, for example) is the end of a longer word.
		narrowStart = leftStart
	return coreStart, narrowStart, narrowEnd, wideStart, wideEnd, short


def _suspicious(text):
	if _memoRevision[0] != dictionary.revision:
		_memo.clear()
		_memoRevision[0] = dictionary.revision
	if text in _memo:
		return _memo[text]
	found = _scan(text)
	if len(_memo) > 60000:
		_memo.clear()
	_memo[text] = found
	return found


def _scan(text):
	"""(core start, core end, kind, narrow start, narrow end, wide start, wide end, short) of every suspicious stretch of one paragraph."""
	found = []
	segments = dictionary.scanSegments(text)
	groups = []
	for number, (start, end, known) in enumerate(segments):
		if known or not text[start:end].strip(_REPEAT_AND_ABBREVIATION):
			continue
		# Two unknown stretches with only a few short known pieces between them are one word the dictionary lacks.
		if groups and 2 <= number - groups[-1][3] <= _MERGE_PIECES + 1 and start - groups[-1][1] <= _MERGE_LETTERS and _THAI_ONLY.match(text[groups[-1][1]:start]) and not (_refineWindow(text, groups[-1][0], groups[-1][1], 0) is not None and _refineWindow(text, start, end, 0) is not None):
			groups[-1] = (groups[-1][0], end, groups[-1][2], number)
		else:
			groups.append((start, end, number, number))
	for start, end, first, last in groups:
		if corrections.isSettled(text, start, end) or _isLoanEnding(text, start, end):
			continue
		coreStart, narrowStart, narrowEnd, wideStart, wideEnd, short = _windows(text, segments, start, end, first, last)
		if dictionary.isUserWord(text[narrowStart:narrowEnd]):
			continue
		found.append((coreStart, end, KIND_UNKNOWN, narrowStart, narrowEnd, wideStart, wideEnd, short))
	for pattern in (_ODD_SYMBOLS, _STRAY_MARK):
		for match in pattern.finditer(text):
			found.append((match.start(), match.end(), KIND_JUNK, match.start(), match.end(), match.start(), match.end(), False))
	found.sort()
	cleaned = []
	taken = 0
	for item in found:
		if cleaned and item[0] < cleaned[-1][1]:
			continue
		# A window never reaches into the window before it.
		item = item[:3] + (max(item[3], min(taken, item[0])), item[4], max(item[5], min(taken, item[0])), item[6], item[7])
		taken = max(item[4], item[6])
		cleaned.append(item)
	return cleaned


_SWITCH_INTERVAL = 0.0005


def _politely(function):
	"""Runs a long scan so that NVDA's own thread gets the interpreter back quickly.

	A thread that only computes keeps the interpreter for 5 ms at a time, and NVDA's main thread, which asks for it
	hundreds of times to handle one key press, then answers a second late. A shorter switch interval removes the lag.
	"""

	def wrapper(*args, **kwargs):
		previous = sys.getswitchinterval()
		sys.setswitchinterval(_SWITCH_INTERVAL)
		try:
			return function(*args, **kwargs)
		finally:
			sys.setswitchinterval(previous)

	wrapper.__name__ = function.__name__
	wrapper.__doc__ = function.__doc__
	return wrapper


_IGNORED_MIN_LENGTH = 3
_IGNORED_MAX_COUNT = 3000


def _insideIgnored(text, start, end, words):
	"""True when the window is part of an ignored word that stands in the text exactly as it was saved.

	A word typed in the Edit window is saved whole (an abbreviation with its full stop, for example), but the list holds
	only the stretch the check could not read, so the window is compared with the saved word around it.
	"""
	if not words or len(words) > _IGNORED_MAX_COUNT:
		return False
	window = text[start:end]
	for word in words:
		offset = word.find(window)
		while offset >= 0 and len(word) > len(window):
			first = start - offset
			if first >= 0 and text[first:first + len(word)] == word:
				return True
			offset = word.find(window, offset + 1)
	return False


@_politely
def findIssues(document, ignored=()):
	"""Distinct suspicious words in the order they first appear in the document.

	Words the user marked as correct (ignoredWords.txt), abbreviations and words of the user dictionary are left out.
	"""
	ignored = set(ignored) | corrections.ignoredWords()
	longIgnored = [word for word in ignored if len(word) >= _IGNORED_MIN_LENGTH]
	found = []
	counts = collections.Counter()
	for index, text in enumerate(document.paragraphs):
		if _PAGE_LINE.match(text):
			continue
		for item in _suspicious(text):
			found.append((index, item))
			counts[text[item[0]:item[1]]] += 1
	issues = {}
	order = []
	taken = {}
	for index, (start, end, kind, narrowStart, narrowEnd, wideStart, wideEnd, short) in found:
		text = document.paragraphs[index]
		if kind == KIND_UNKNOWN:
			repair = _refineWindow(text, start, end, taken.get(index, 0))
			if repair is not None and _cutsKnownWord(text, start + repair[0], end + repair[1]):
				repair = (0, 0)  # keep the unknown stretch itself; the user widens it in the Edit window
			if repair is not None:
				start += repair[0]
				end += repair[1]
			elif counts[text[start:end]] <= (_WIDE_MAX_COUNT if short else _RARE_MAX_COUNT):
				# A stretch that repeats is a name or a loanword: it keeps the narrow window, and only its left neighbour
				# when it is short, because the right neighbour is then usually a word of its own. A rare stretch is more
				# likely damage, so a short one takes the wide window.
				start, end = (wideStart, wideEnd) if short else (narrowStart, narrowEnd)
			else:
				# A leading vowel cannot end a word, so a stretch that ends with one takes the piece after it (a name such
				# as the one ending in e-a).
				start, end = (narrowStart, narrowEnd if text[end - 1] in _STARTS_WORD else end) if short else (narrowStart, narrowEnd)
		if start < taken.get(index, 0):
			continue
		taken[index] = end
		word = text[start:end]
		if word in ignored or (kind == KIND_UNKNOWN and dictionary.isUserWord(word)) or _insideIgnored(text, start, end, longIgnored):
			continue
		issue = issues.get(word)
		if issue is None:
			issue = issues[word] = Issue(word, kind)
			order.append(issue)
		issue.places.append((index, start, end))
	for issue in order:
		index, start, end = issue.places[0]
		text = document.paragraphs[index]
		issue.context = (text[max(0, start - _CONTEXT):start], text[end:end + _CONTEXT])
	order = _mergeRare(document, order, ignored)
	return order


_CHEAP_PAIRS = _CONFUSED + ("\u0e0a\u0e10", "\u0e10\u0e16")
_CONSONANTS = "".join(chr(code) for code in range(0x0e01, 0x0e2f))
_MAX_COST = 31
# Costs of one edit, in tenths. Lower is a likelier OCR mistake.
_COST_CONFUSABLE = 10
_COST_TONE_ADDED = 10
_COST_VOWEL_PAIR = 11
_COST_TONE_SWAPPED = 12
_COST_TONE_REMOVED = 13
_COST_OTHER_CONSONANT = 20
_COST_LETTER_REMOVED = 25
_COST_LEADING_ADDED = 10
_COST_VOWEL_REMOVED = 13
_COST_DROPPED = 14
_DROPPED = "\u0e2d\u0e32\u0e30\u0e23\u0e19\u0e07"
_RESTRICT_LONGER_THAN = 6
_RESTRICTED_MARKS = _TONES + "\u0e31"
_LEADING_VOWELS = "\u0e40\u0e41\u0e42\u0e43\u0e44"
_UPPER_VOWELS = "\u0e34\u0e35\u0e36\u0e37"


def _cheapSteps(word, restricted=False):
	"""(spelling, cost) one cheap edit away: a confusable consonant, a paired vowel, or a tone mark added, swapped or removed.

	restricted leaves out the added marks, which keeps the search short for a long word."""
	for position, char in enumerate(word):
		head, tail = word[:position], word[position + 1:]
		for pair in _CHEAP_PAIRS:
			if char in pair:
				yield head + pair[1 - pair.index(char)] + tail, _COST_CONFUSABLE
		for pair in _VOWEL_PAIRS:
			if char in pair:
				yield head + pair[1 - pair.index(char)] + tail, _COST_VOWEL_PAIR
		if char in _TONES:
			yield head + tail, _COST_TONE_REMOVED
			for tone in _TONES:
				if tone != char:
					yield head + tone + tail, _COST_TONE_SWAPPED
	for position in range(1, len(word) + 1):
		for mark in (_RESTRICTED_MARKS if restricted else _INSERTED):
			yield word[:position] + mark + word[position:], _COST_TONE_ADDED if mark in _TONES else _COST_VOWEL_PAIR + 1


def _costlySteps(word):
	"""(spelling, cost) one costly edit away: any other consonant in one place, or one letter less."""
	for position, char in enumerate(word):
		head, tail = word[:position], word[position + 1:]
		if "\u0e01" <= char <= "\u0e2e":
			for other in _CONSONANTS:
				if other != char:
					yield head + other + tail, _COST_OTHER_CONSONANT
		yield head + tail, _COST_LETTER_REMOVED


def _frontSteps(word):
	"""(spelling, cost) with a leading vowel put in front or an upper vowel mark dropped.

	OCR often reads a leading vowel together with the next letter as one wrong shape, so the vowel is missing in front of
	the consonant and a stray upper vowel sits above it.
	"""
	for vowel in _LEADING_VOWELS:
		yield vowel + word, _COST_LEADING_ADDED
	for position, char in enumerate(word):
		if char in _UPPER_VOWELS:
			yield word[:position] + word[position + 1:], _COST_VOWEL_REMOVED


def _droppedSteps(word):
	"""(spelling, cost) with one letter put back that OCR often loses, such as the o ang at the end of a word."""
	for position in range(1, len(word) + 1):
		for letter in _DROPPED:
			yield word[:position] + letter + word[position:], _COST_DROPPED


def _candidates(word):
	"""{spelling: cost} within _MAX_COST: up to two cheap edits, or one costly and one cheap edit."""
	found = {}

	def keep(spelling, cost):
		if spelling and spelling != word and cost <= _MAX_COST and cost < found.get(spelling, _MAX_COST + 1):
			found[spelling] = cost

	restricted = len(word) > _RESTRICT_LONGER_THAN
	firstCheap = {}
	for spelling, cost in _cheapSteps(word, restricted):
		if cost < firstCheap.get(spelling, 99):
			firstCheap[spelling] = cost
	for spelling, cost in firstCheap.items():
		keep(spelling, cost)
		for second, secondCost in _cheapSteps(spelling, restricted):
			keep(second, cost + secondCost)
	for spelling, cost in _costlySteps(word):
		keep(spelling, cost)
		for second, secondCost in _cheapSteps(spelling, restricted):
			keep(second, cost + secondCost)
	for spelling, cost in _frontSteps(word):
		keep(spelling, cost)
		for second, secondCost in _cheapSteps(spelling, restricted):
			keep(second, cost + secondCost)
		for second, secondCost in _frontSteps(spelling):
			keep(second, cost + secondCost)
	if not restricted:
		for spelling, cost in _droppedSteps(word):
			keep(spelling, cost)
			for second, secondCost in _cheapSteps(spelling):
				keep(second, cost + secondCost)
	return found


_PAIR_COSTS = {}
for _pair in _CHEAP_PAIRS:
	_PAIR_COSTS[_pair] = _COST_CONFUSABLE
	_PAIR_COSTS[_pair[::-1]] = _COST_CONFUSABLE
for _pair in _VOWEL_PAIRS:
	_PAIR_COSTS[_pair] = _COST_VOWEL_PAIR
	_PAIR_COSTS[_pair[::-1]] = _COST_VOWEL_PAIR
for _first in "\u0e34\u0e35\u0e36\u0e37":
	for _second in "\u0e34\u0e35\u0e36\u0e37":
		if _first != _second and (_first, _second) not in _PAIR_COSTS:
			_PAIR_COSTS[(_first, _second)] = _COST_VOWEL_PAIR + 3
for _first in _TONES:
	for _second in _TONES:
		if _first != _second:
			_PAIR_COSTS[(_first, _second)] = _COST_TONE_SWAPPED
_SUGGEST_MAX_COST = 36
_SUGGEST_LOOKED_AT = 80
# Letters in the form of _CANON, the form the keys of the word index have.
_INSERT_LETTERS = "\u0e2d\u0e30\u0e23\u0e19\u0e07\u0e27\u0e22\u0e40\u0e31\u0e34\u0e38\u0e47\u0e4c"
_REFINE_LEFT = 2
_REFINE_RIGHT = 6
_REFINE_MAX_COST = 31
_REFINE_RATE = 45
_REFINE_NEIGHBOUR = 8
_STRAY_LEADING_COST = 10


def _buildCanon():
	"""Letters that OCR confuses share one form, tone marks vanish: words that differ only in such letters get the same key."""
	parent = {}

	def find(item):
		while parent.setdefault(item, item) != item:
			parent[item] = parent[parent[item]]
			item = parent[item]
		return item

	for pair in _CHEAP_PAIRS:
		first, second = find(pair[0]), find(pair[1])
		if first != second:
			parent[max(first, second)] = min(first, second)
	table = {char: find(char) for char in list(parent)}
	for pair in _VOWEL_PAIRS:
		table[pair[1]] = pair[0]
	for char in "\u0e35\u0e36\u0e37":
		table[char] = "\u0e34"
	table["\u0e39"] = "\u0e38"
	for tone in _TONES:
		table[tone] = ""
	return table


_CANON = _buildCanon()
_wordIndex = {}
_wordIndexRevision = [-1]


def _canon(text):
	return "".join(_CANON.get(char, char) for char in text)


def _indexOfWords():
	words = dictionary.allWords()
	if _wordIndexRevision[0] != dictionary.revision or not _wordIndex:
		_wordIndex.clear()
		for word in words:
			_wordIndex.setdefault(_canon(word), []).append(word)
		_wordIndexRevision[0] = dictionary.revision
	return _wordIndex


def _variants(canon, thorough):
	"""{key: level}: the form itself, with a stray letter deleted, and when thorough with two deleted or one put back."""
	keys = {canon: 0}
	size = len(canon)
	for position in range(size):
		keys.setdefault(canon[:position] + canon[position + 1:], 1)
	if thorough:
		if size <= 10:
			for first in range(size):
				for second in range(first + 1, size):
					keys.setdefault(canon[:first] + canon[first + 1:second] + canon[second + 1:], 2)
		if size <= 12:
			for position in range(size + 1):
				for letter in _INSERT_LETTERS:
					keys.setdefault(canon[:position] + letter + canon[position:], 1)
	keys.pop("", None)
	return keys


def _swapCost(first, second):
	if first == second:
		return 0
	cost = _PAIR_COSTS.get((first, second))
	if cost is not None:
		return cost
	if "\u0e01" <= first <= "\u0e2e" and "\u0e01" <= second <= "\u0e2e":
		return _COST_OTHER_CONSONANT
	return 2 * _COST_LETTER_REMOVED


def _insertCost(char):
	if char in _TONES:
		return _COST_TONE_ADDED
	if char in _MARKS:
		return _COST_VOWEL_PAIR + 1
	if char in _LEADING_VOWELS:
		return _COST_LEADING_ADDED
	if char in _DROPPED:
		return _COST_DROPPED
	return _COST_LETTER_REMOVED


def _deleteCost(text, position):
	char = text[position]
	if char == "\u0e44" and text[position + 1:position + 2] == "\u0e27":
		return _STRAY_LEADING_COST
	if char in _MARKS or char in _LEADING_VOWELS:
		return _COST_TONE_REMOVED
	return _COST_LETTER_REMOVED


def _editCost(source, target):
	"""Weighted distance from the recognized text to a dictionary word, in tenths; lower is a likelier OCR slip."""
	previous = [0]
	for char in target:
		previous.append(previous[-1] + _insertCost(char))
	for row, char in enumerate(source):
		removal = _deleteCost(source, row)
		current = [previous[0] + removal]
		for column, other in enumerate(target):
			current.append(min(previous[column] + _swapCost(char, other), previous[column + 1] + removal, current[column] + _insertCost(other)))
		previous = current
	return previous[-1]


def _lookup(text, thorough):
	"""{dictionary word: edit cost} of the words that the text may be a misreading of; only entries of the word lists."""
	index = _indexOfWords()
	levels = {}
	for key, level in _variants(_canon(text), thorough).items():
		for word in index.get(key, ()):
			if word != text and level < levels.get(word, 9):
				levels[word] = level
	ordered = sorted(levels, key=lambda word: (levels[word], abs(len(word) - len(text))))
	found = {}
	for word in ordered[:_SUGGEST_LOOKED_AT]:
		cost = _editCost(text, word)
		if cost <= _SUGGEST_MAX_COST:
			found[word] = cost
	return found


_refineMemo = {}


def _boundaries(text, start, end, floor):
	"""Edges a short window may grow to: inside its Thai run, never between a letter and its mark."""
	lefts = [start]
	cursor = start
	seen = 0
	while cursor > floor and seen < _REFINE_LEFT and "\u0e01" <= text[cursor - 1] <= "\u0e4e":
		cursor -= 1
		if text[cursor] not in _MARKS:
			seen += 1
			lefts.append(cursor)
	rights = [end]
	cursor = end
	seen = 0
	while cursor < len(text) and seen < _REFINE_RIGHT and "\u0e01" <= text[cursor] <= "\u0e4e":
		cursor += 1
		if text[cursor - 1] not in _MARKS:
			seen += 1
		if cursor == len(text) or text[cursor] not in _MARKS:
			rights.append(cursor)
	return lefts, rights


_quickMemo = {}


def _quickLookup(word):
	key = (dictionary.revision, word)
	found = _quickMemo.get(key)
	if found is None:
		if len(_quickMemo) > 60000:
			_quickMemo.clear()
		found = _quickMemo[key] = _lookup(word, False)
	return found


def _startsWord(text, position):
	if position >= len(text) or not "\u0e01" <= text[position] <= "\u0e4e":
		return True
	return any(dictionary.isWord(text[position:position + length]) for length in range(2, _REFINE_NEIGHBOUR + 1))


def _endsWord(text, position, floor):
	if position <= floor or not "\u0e01" <= text[position - 1] <= "\u0e4e":
		return True
	return any(position - length >= floor and dictionary.isWord(text[position - length:position]) for length in range(2, _REFINE_NEIGHBOUR + 1))


def _refineSearch(text, start, end, floor):
	lefts, rights = _boundaries(text, start, end, floor)
	best = None
	for left in lefts:
		for right in rights:
			word = text[left:right]
			visible = _visible(word)
			if not visible or dictionary.isWord(word):
				continue
			found = _quickLookup(word)
			if not found:
				continue
			cost = min(found.values())
			# One cheap edit is believable in a window of three letters, two in a longer one: the allowed cost grows
			# with the visible letters, so a guess at a one letter fragment never qualifies.
			if cost > _REFINE_MAX_COST or cost * 10 > _REFINE_RATE * visible:
				continue
			# An edge that leaves a lone letter of the same word outside the window (the o ang of a word cut short) is
			# worse than any window that ends where the next word begins.
			orphans = dictionary.unknownCount(text[right:right + _REFINE_NEIGHBOUR]) + dictionary.unknownCount(text[max(floor, left - _REFINE_NEIGHBOUR):left])
			clean = (not _startsWord(text, right)) + (not _endsWord(text, left, floor))
			if best is None or (clean, orphans, visible, cost) < best[0]:
				best = ((clean, orphans, visible, cost), left, right)
	if best is None:
		return None
	return best[1] - start, best[2] - end


def _refineWindow(text, start, end, floor):
	"""(shift of the start, shift of the end) of the damaged word around an unknown stretch, or None when no repair is close.

	A stray letter OCR put in front of a known word, or a word cut short, shows as a one or two letter window that no
	dictionary word is close to. The window grows left and right while a repaired spelling of the grown text is a word
	of the lists; the cheapest repair per letter wins.
	"""
	key = (dictionary.revision, text[max(floor, start - 8):start], text[start:end], text[end:end + 14])
	cached = _refineMemo.get(key)
	if cached is None:
		if len(_refineMemo) > 40000:
			_refineMemo.clear()
		cached = _refineMemo[key] = _refineSearch(text, start, end, floor)
	return cached


def suggest(word, before, after, corpus):
	"""Spellings that are entries of thaiDic.txt or of the user dictionary, closest first, at most _MAX_SUGGESTIONS.

	Words are found through a key that ignores tone marks and merges letters OCR confuses, so a stray letter, a wrong
	vowel or a lost letter does not hide the right word. Ranked by edit cost, then how often the spelling occurs in the
	document. A spelling must not leave the surrounding text with more unknown letters than the original. A repeat mark at
	the end is kept as it is.
	"""
	core = word.rstrip(_REPEAT_AND_ABBREVIATION)
	tail = word[len(core):]
	if not core:
		return []
	costs = _lookup(core, True)
	for spelling, cost in _candidates(core).items():
		if dictionary.isWord(spelling) and cost < costs.get(spelling, _MAX_COST + 1):
			costs[spelling] = cost
	original = dictionary.segmentScore(before + word + after)[0]
	ranked = []
	for spelling, cost in sorted(costs.items(), key=lambda item: item[1])[:_SUGGEST_LOOKED_AT]:
		if dictionary.segmentScore(before + spelling + tail + after)[0] > original:
			continue
		ranked.append((cost, -corpus.count(spelling + tail), abs(len(spelling) - len(core)), spelling + tail))
	ranked.sort()
	chosen = [item[3] for item in ranked]
	return chosen[:_MAX_SUGGESTIONS]


def _growOne(text, start, end, before, after, loose):
	"""(first, last) of the place stretched by the letters before and after it, or None when the text around differs.

	With loose set, spaces in the document between the letters are skipped and become part of the place: OCR often
	puts a space inside a word, so the typed letters are found across that space.
	"""
	first = start
	for char in reversed(before):
		while loose and first > 0 and text[first - 1] in _GAP_CHARS:
			first -= 1
		if first <= 0 or text[first - 1] != char:
			return None
		first -= 1
	last = end
	for char in after:
		while loose and last < len(text) and text[last] in _GAP_CHARS:
			last += 1
		if last >= len(text) or text[last] != char:
			return None
		last += 1
	return first, last


def _cutsKnownWord(text, first, last):
	"""True when either edge of the stretch falls inside a word of the dictionary that the scan found there."""
	for start, end, known in dictionary.scanSegments(text):
		if known and (start < first < end or start < last < end):
			return True
	return False


def _grownPlaces(document, places, before, after):
	"""The places stretched by the letters before and after them, or None when no place has that text around it.

	A place whose surroundings differ (the same stretch damaged in another way) is left out of the result, not
	allowed to block the others: a name seen a hundred times is read slightly differently in a few of them.
	"""
	grown = []
	lastEnd = {}
	for index, start, end in sorted(places):
		text = document.paragraphs[index]
		span = _growOne(text, start, end, before, after, False) or _growOne(text, start, end, before, after, True)
		if span is None or span[0] < lastEnd.get(index, 0):
			continue
		lastEnd[index] = span[1]
		grown.append((index, span[0], span[1]))
	return grown or None


_GAP_CHARS = " \t\u00a0"


def _relocatedPlaces(document, places, spelling):
	"""The places moved to where the typed spelling stands in the same paragraph, or None when it stands nowhere near.

	The user may type the word as it really is on the line even when the listed stretch was cut in the wrong place
	(it started too late and ended inside the next word). The typed text is searched around each place, across spaces,
	and the place that overlaps it most is taken.
	"""
	moved = []
	lastEnd = {}
	for index, start, end in sorted(places):
		text = document.paragraphs[index]
		best = None
		for first in range(max(0, start - len(spelling)), min(len(text), end + 1)):
			if text[first] != spelling[0]:
				continue
			rest = _growOne(text, first + 1, first + 1, "", spelling[1:], True)
			span = None if rest is None else (first, rest[1])
			if span is None or span[0] < lastEnd.get(index, 0):
				continue
			overlap = min(end, span[1]) - max(start, span[0])
			if overlap < 0:
				continue
			rank = (overlap, -abs(span[0] - start))
			if best is None or rank > best[0]:
				best = (rank, span)
		if best is not None:
			lastEnd[index] = best[1][1]
			moved.append((index, best[1][0], best[1][1]))
	return moved or None


def reconsider(document, issue, spelling):
	"""Takes the spelling the user typed for a listed word and finds dictionary words close to it.

	When the typed text is the listed word with letters in front or behind that the document really has around every
	place of it (the listed word was cut short), the places grow to the typed text and a correction replaces all of it.
	Otherwise the typed text is only a hint: the suggestions are found for it and replace the listed word as it stands.
	Returns the suggestions, or None when nothing was typed or it is the listed word.
	"""
	spelling = spelling.strip()
	if not spelling or spelling == issue.word:
		return None
	if document.corpus is None:
		document.corpus = "\n".join(document.paragraphs)
	inside = issue.word.find(spelling)
	if inside >= 0 and len(spelling) < len(issue.word):
		# The listed stretch holds more than the word: the places shrink to the typed part of it.
		issue.places = [(index, start + inside, start + inside + len(spelling)) for index, start, _end in issue.places]
		issue.word = spelling
	issue.rewrite = False
	offset = spelling.find(issue.word)
	while offset >= 0:
		before, after = spelling[:offset], spelling[offset + len(issue.word):]
		grown = _grownPlaces(document, issue.places, before, after)
		if grown is not None:
			issue.rewrite = any(document.paragraphs[index][start:end] != spelling for index, start, end in grown)
			issue.places = grown
			issue.word = spelling
			break
		offset = spelling.find(issue.word, offset + 1)
	else:
		moved = _relocatedPlaces(document, issue.places, spelling)
		if moved is not None:
			issue.rewrite = any(document.paragraphs[index][start:end] != spelling for index, start, end in moved)
			issue.places = moved
			issue.word = spelling
	issue.typed = spelling if issue.word != spelling else None
	index, start, end = issue.places[0]
	text = document.paragraphs[index]
	issue.context = (text[max(0, start - _CONTEXT):start], text[end:end + _CONTEXT])
	issue.kind = KIND_UNKNOWN
	issue.note = None
	issue.suggestions = suggest(spelling, issue.context[0], issue.context[1], document.corpus)
	if issue.rewrite and dictionary.segmentScore(spelling)[0] == 0:
		# The user joined the pieces into a spelling that is made of known words: it is the correction.
		issue.suggestions = [spelling] + [item for item in issue.suggestions if item != spelling]
	return issue.suggestions


def ensureSuggestions(document, issue):
	"""Fills issue.suggestions on first use; the search is too slow to run for every listed word at once."""
	if issue.suggestions is None:
		issue.suggestions = []
		if issue.kind == KIND_UNKNOWN:
			if document.corpus is None:
				document.corpus = "\n".join(document.paragraphs)
			before, after = issue.context
			issue.suggestions = suggest(issue.word, before, after, document.corpus)
	return issue.suggestions


def _insideLongerWord(text, start, end):
	"""True when letters around the stretch make a longer dictionary word, such as a compound that contains it."""
	for left in range(4):
		if start - left < 0:
			break
		for right in range(8):
			if (left or right) and end + right <= len(text) and dictionary.isWord(text[start - left:end + right]):
				return True
	return False


def _overlaps(place, others):
	return any(other[0] == place[0] and place[1] < other[2] and other[1] < place[2] for other in others)


def _mergeRare(document, order, ignored):
	"""Adds the rare spellings of frequent words and puts all issues in document order."""
	taken = [place for issue in order for place in issue.places]
	merged = list(order)
	if document._rare is None or document._rare[0] != document.revision:
		document._rare = (document.revision, findRareSpellings(document))
	for issue in document._rare[1]:
		if issue.word in ignored or dictionary.isUserWord(issue.word):
			continue
		issue.places = [place for place in issue.places if not _overlaps(place, taken)]
		if issue.places:
			merged.append(issue)
	merged.sort(key=lambda issue: issue.places[0])
	return merged


def findRareSpellings(document, ignored=()):
	"""Known words that appear once or twice where a one-edit spelling that the document uses far more often also fits.

	A dictionary cannot see these mistakes (a word with a lost tone mark is often another word). The evidence is the
	document itself: the frequent spelling occurs in the same two letters of context elsewhere, the rare one does not.
	"""
	counts = collections.Counter()
	places = collections.defaultdict(list)
	for index, text in enumerate(document.paragraphs):
		if _PAGE_LINE.match(text):
			continue
		for start, end, known in dictionary.segments(text):
			if known and end - start >= _RARE_MIN_LETTERS:
				word = text[start:end]
				counts[word] += 1
				if counts[word] <= _RARE_MAX_COUNT:
					places[word].append((index, start, end))
	corpus = "\n".join(text for text in document.paragraphs if not _PAGE_LINE.match(text))
	issues = []
	for word, count in counts.items():
		if count > _RARE_MAX_COUNT or word in ignored or dictionary.isUserWord(word):
			continue
		variants = {}
		for spelling, _cost in _cheapSteps(word):
			frequent = counts.get(spelling, 0)
			if frequent >= _RARE_MIN_FREQUENT and frequent >= _RARE_RATIO * count:
				variants[spelling] = frequent
		if not variants:
			continue
		flagged = []
		for index, start, end in places[word]:
			text = document.paragraphs[index]
			if _insideLongerWord(text, start, end):
				continue
			left, right = text[max(0, start - _RARE_CONTEXT):start], text[end:end + _RARE_CONTEXT]
			for spelling in variants:
				# Evidence is needed on both sides. A word at the end of a line has only one side, and a spelling that
				# is a real word of its own (a verb for repairing against one for hiding) cannot be judged from one side.
				if len(left) < _RARE_CONTEXT or len(right) < _RARE_CONTEXT:
					continue
				if corpus.count(left + spelling) >= 2 and corpus.count(left + word) <= count and corpus.count(spelling + right) >= 2 and corpus.count(word + right) <= count:
					flagged.append((index, start, end))
					break
		if flagged:
			issue = Issue(word, KIND_RARE)
			issue.places = flagged
			best = sorted(variants, key=lambda spelling: -variants[spelling])[:_MAX_SUGGESTIONS]
			issue.suggestions = best
			issue.note = (best[0], variants[best[0]])
			index, start, end = flagged[0]
			text = document.paragraphs[index]
			issue.context = (text[max(0, start - _CONTEXT):start], text[end:end + _CONTEXT])
			issues.append(issue)
	return issues


def editsFor(issues, replacements):
	"""replacements: {word: new text}. Edits for every place of those words."""
	edits = []
	for issue in issues:
		if issue.word in replacements:
			edits.extend((index, start, end, replacements[issue.word]) for index, start, end in issue.places)
	return edits


def countIssues(path):
	"""How many words the spelling error window lists for the file, or None when the file cannot be read."""
	try:
		return len(findIssues(Document(path)))
	except (OSError, ValueError, KeyError, zipfile.BadZipFile):
		return None


_CERTAIN_COST = 11
_CERTAIN_SEEN = 3
_LARGE_DOCUMENT = 10
_LARGE_COST = 13
_LARGE_SEEN = 8
_LARGE_RATIO = 8


def _certainSpelling(word, before, after, corpus, large=False):
	"""The one dictionary word that is a single cheap edit away, when the document uses it elsewhere; otherwise None.

	A document of ten pages or more has enough text to judge by: then the edit may also remove or swap a tone mark, and
	the spelling must occur at least eight times and eight times as often as the word it replaces."""
	maxCost = _LARGE_COST if large else _CERTAIN_COST
	seen = _LARGE_SEEN if large else _CERTAIN_SEEN
	core = word.rstrip(_REPEAT_AND_ABBREVIATION)
	tail = word[len(core):]
	if not core:
		return None
	original = dictionary.segmentScore(before + word + after)[0]
	found = []
	for spelling, cost in _candidates(core).items():
		if cost > maxCost or not dictionary.isWord(spelling):
			continue
		used = corpus.count(spelling + tail)
		if used < seen or (large and used < _LARGE_RATIO * max(1, corpus.count(word))):
			continue
		if dictionary.segmentScore(before + spelling + tail + after)[0] > original:
			continue
		found.append((cost, spelling + tail))
	found.sort()
	if found and (len(found) == 1 or found[1][0] > found[0][0]):
		return found[0][1]
	return None


class _Lines(Document):
	"""The lines of a conversion, held like the paragraphs of a document that is not a file."""

	def __init__(self, texts):
		self.path = ""
		self.kind = ""
		self.corpus = None
		self.revision = 0
		self._rare = None
		self.paragraphs = list(texts)


@_politely
def autoCorrectPages(pages):
	"""Corrects words that are rare in the document where one cheap edit gives a dictionary word the document uses elsewhere.

	Only a stretch the dictionary does not know that occurs once or twice, only one cheap edit (a confusable consonant, a
	tone mark, a paired vowel) and only when that edit gives exactly one candidate. Every correction is remembered in
	corrections.txt. Returns how many lines changed.
	"""
	positions = [(page, number) for page in pages for number in range(len(page.lines))]
	lines = _Lines([page.lines[number]["text"] for page, number in positions])
	lines.corpus = "\n".join(lines.paragraphs)
	edits = []
	chosen = []
	for issue in findIssues(lines):
		if issue.kind != KIND_UNKNOWN or issue.count > _RARE_MAX_COUNT:
			continue
		before, after = issue.context
		right = _certainSpelling(issue.word, before, after, lines.corpus, len(pages) >= _LARGE_DOCUMENT)
		if right:
			edits.extend((index, start, end, right) for index, start, end in issue.places)
			chosen.append((issue.word, right))
	if not edits:
		return 0
	lines.applyEdits(edits)
	changed = 0
	for (page, number), text in zip(positions, lines.paragraphs):
		if text != page.lines[number]["text"]:
			page.lines[number] = dict(page.lines[number], text=text)
			changed += 1
	for wrong, right in chosen:
		corrections.learn(wrong, right)
	return changed
