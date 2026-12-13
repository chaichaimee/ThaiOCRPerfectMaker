# readingMerge.py

"""Combines the readings of one line made at several render sizes, and settles spelling from the whole document."""

import difflib

_TONE_MARKS = "\u0e48\u0e49\u0e4a\u0e4b"
_THAI_FIRST = "\u0e01"
_THAI_LAST = "\u0e4e"
_WINDOW = 7
_CONTEXT = 3
_MIN_COUNT = 3
_MIN_RATIO = 4
_MAX_EDIT = 3


def _bare(text):
	return text.replace(" ", "")


def _baseOf(text):
	return "".join(char for char in text if char not in _TONE_MARKS and char != " ")


def _marksByIndex(text):
	"""Maps the index of a letter (tone marks and spaces not counted) to the tone mark written on it."""
	marks = {}
	index = -1
	for char in text:
		if char == " ":
			continue
		if char in _TONE_MARKS:
			if index >= 0 and index not in marks:
				marks[index] = char
		else:
			index += 1
	return marks


def _render(layout, marks):
	result = []
	index = -1
	for char in layout:
		if char == " ":
			result.append(char)
			continue
		if char in _TONE_MARKS:
			continue
		index += 1
		result.append(char)
		if index in marks:
			result.append(marks[index])
	return "".join(result)


def mergeMarks(chosen, others, unknownCount):
	"""Returns the chosen reading with the tone marks that other readings of the same letters carry.

	The recognizer drops tone marks far more often than it invents them, and the reading that most renders agree on is
	often the one that dropped them. A mark seen in any reading is kept unless it leaves the dictionary knowing fewer
	letters of the surrounding text than the reading without it.
	"""
	base = _baseOf(chosen)
	same = [text for text in others if _baseOf(text) == base]
	if not same:
		return chosen
	votes = {}
	for text in [chosen] + same:
		for index, mark in _marksByIndex(text).items():
			counts = votes.setdefault(index, {})
			counts[mark] = counts.get(mark, 0) + 1
	current = _marksByIndex(chosen)
	total = 1 + len(same)
	for index, counts in sorted(votes.items()):
		have = current.get(index)
		if len(counts) == 1 and have is not None and counts[have] == total:
			continue
		low = max(0, index - _WINDOW)
		scored = []
		for mark in [None] + list(counts):
			trial = dict(current)
			if mark is None:
				trial.pop(index, None)
			else:
				trial[index] = mark
			local = _render(base[low:index + _WINDOW + 1], dict((key - low, value) for key, value in trial.items() if low <= key <= index + _WINDOW))
			scored.append((unknownCount(local), mark is None, 0 if mark is None else -counts[mark], mark))
		best = min(scored, key=lambda item: item[:3])[3]
		if best is None:
			current.pop(index, None)
		else:
			current[index] = best
	layout = max([chosen] + same, key=lambda text: text.count(" "))
	return _render(layout, current)


def _isThai(text):
	return all(_THAI_FIRST <= char <= _THAI_LAST for char in text)


def settleFromDocument(entries):
	"""entries: list of (text, alternative readings). Returns (new texts, number of edits).

	Where an alternative reading spells a stretch differently, the spelling used far more often elsewhere in the
	document wins. Only Thai letters and marks are edited; punctuation is never touched.
	"""
	corpus = "".join(_bare(text) for text, _ in entries)
	results = []
	edits = 0
	for text, alternatives in entries:
		bare = _bare(text)
		positions = [index for index, char in enumerate(text) if char != " "]
		chosenEdits = []
		for alternative in alternatives:
			other = _bare(alternative)
			if other == bare:
				continue
			matcher = difflib.SequenceMatcher(None, bare, other, autojunk=False)
			for tag, i1, i2, j1, j2 in matcher.get_opcodes():
				if tag == "equal" or i2 == i1 or i2 - i1 > _MAX_EDIT or j2 - j1 > _MAX_EDIT:
					continue
				if i1 < _CONTEXT or not _isThai(bare[i1:i2]) or not _isThai(other[j1:j2]):
					continue
				left, right = bare[i1 - _CONTEXT:i1], bare[i2:i2 + _CONTEXT]
				if not _isThai(left + right):
					continue
				present = corpus.count(left + bare[i1:i2] + right) - 1
				wanted = corpus.count(left + other[j1:j2] + right)
				if wanted >= _MIN_COUNT and wanted >= _MIN_RATIO * max(1, present):
					chosenEdits.append((i1, i2, other[j1:j2], wanted))
		if chosenEdits:
			chosenEdits.sort(key=lambda edit: -edit[3])
			accepted = []
			for edit in chosenEdits:
				if all(edit[1] <= other[0] or edit[0] >= other[1] for other in accepted):
					accepted.append(edit)
			characters = list(text)
			for start, end, replacement, _ in sorted(accepted, key=lambda edit: -edit[0]):
				characters[positions[start]:positions[end - 1] + 1] = list(replacement)
				edits += 1
			text = "".join(characters)
		results.append(text)
	return results, edits
