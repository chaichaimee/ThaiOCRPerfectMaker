# spellFix.py

# The recognizer often confuses the vowels sara ue, sara uee and sara ii, which differ by one small stroke. A word that appears
# many times in a book (a name, for example) is usually read correctly most of the time, so each reading is compared
# with the same few letters read the other way elsewhere in the document, and the clear minority is corrected.

from collections import Counter

_GROUP = "\u0e36\u0e37\u0e35"
_REACH = 2
_MIN_SWAPPED_COUNT = 3
_MIN_RATIO = 3


def _contextOf(text, index):
	left = text[max(0, index - _REACH):index]
	right = text[index + 1:index + 1 + _REACH]
	if " " in left:
		left = left[left.rindex(" ") + 1:]
	if " " in right:
		right = right[:right.index(" ")]
	return left, right


def _keys(text):
	for index, char in enumerate(text):
		if char not in _GROUP:
			continue
		left, right = _contextOf(text, index)
		if len(left) + len(right) >= 2:
			yield index, (left, char, right)


def _alternatives(key):
	left, char, right = key
	return [(left, other, right) for other in _GROUP if other != char]


def voteVowels(pageLines):
	"""pageLines: list (one entry per page) of lists of line dicts. Corrects lines in place; returns the number of fixes."""
	counts = Counter()
	for lines in pageLines:
		for line in lines:
			for _index, key in _keys(line["text"]):
				counts[key] += 1
	fixes = 0
	for lines in pageLines:
		for position, line in enumerate(lines):
			text = line["text"]
			changed = list(text)
			touched = 0
			for index, key in _keys(text):
				best = max(_alternatives(key), key=lambda other: counts[other])
				if counts[best] >= _MIN_SWAPPED_COUNT and counts[best] >= _MIN_RATIO * counts[key]:
					changed[index] = best[1]
					touched += 1
			if touched:
				corrected = dict(line)
				corrected["text"] = "".join(changed)
				lines[position] = corrected
				fixes += touched
	return fixes
