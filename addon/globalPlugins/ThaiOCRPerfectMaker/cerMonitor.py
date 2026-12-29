# cerMonitor.py

# Character level monitor for the recognizer. The Open Thai OCR model decodes every line greedily and reports one
# confidence per line, so a wrong character that the model nearly chose differently stays invisible (a line with a
# wrong word was seen at 0.945). The probabilities behind that choice are still there. This module records, for every
# character the model emitted, the other characters it nearly chose, and the characters it nearly emitted between two
# others (a lost letter or tone mark). A line is then changed only when one of those second choices makes the line
# spell better against the word list. The model proposes, the dictionary decides, and nothing else is touched.

import logHandler

from . import dictionary

# A second choice must have at least this probability in the frames of the emitted character.
SUBSTITUTE_MIN = 0.2
# A lost character must reach this probability inside a gap where the model was not sure of a blank.
INSERT_MIN = 0.2
INSERT_BLANK_MAX = 0.85
# A change that only merges words (the unknown letters stay equal) needs a more convincing second choice.
MERGE_MIN = 0.3
_CHOICES = 2
_THAI_FIRST = "\u0e01"
_THAI_LAST = "\u0e4e"
# A line with more unknown letters than this is damaged too badly for a second choice to be trusted (a decorative
# running title, a stamp): the dictionary can prefer one garbage spelling to another.
MAX_UNKNOWN = 3
# A second choice replaces a character only inside its own class, because the model confuses look-alike letters and
# marks of one kind, not a consonant with a mark.
_CLASSES = (
	"".join(chr(code) for code in range(0x0e01, 0x0e2f)),
	"\u0e48\u0e49\u0e4a\u0e4b",
	"\u0e31\u0e34\u0e35\u0e36\u0e37\u0e47\u0e4c\u0e4d",
	"\u0e38\u0e39",
	"\u0e30\u0e32\u0e33",
	"\u0e40\u0e41\u0e42\u0e43\u0e44",
)


def _isThai(char):
	return len(char) == 1 and _THAI_FIRST <= char <= _THAI_LAST


def _sameClass(first, second):
	return any(first in group and second in group for group in _CLASSES)


def install(module):
	"""Teach the loaded runtime module to keep the second choices. Returns True when the hooks are in place.

	The runtime is downloaded code, so every assumption is checked and any surprise leaves the runtime untouched.
	"""
	if getattr(module, "_cerMonitorInstalled", False):
		return True
	engineClass = getattr(module, "LineOCR", None)
	original = getattr(engineClass, "_ctc_detail", None)
	originalWords = getattr(module, "_words", None)
	if original is None or originalWords is None:
		logHandler.log.warning("ThaiOCRPerfectMaker: CER monitor not installed, the runtime has a different shape")
		return False

	def ctcDetail(self, p, stride, width):
		text, confidence, chars = original(self, p, stride, width)
		try:
			chars = _annotate(self.chars, p, chars)
		except (AttributeError, IndexError, TypeError, ValueError):
			logHandler.log.debugWarning("ThaiOCRPerfectMaker: CER monitor could not read a probability matrix", exc_info=True)
		return text, confidence, chars

	def words(chars, box, text, confidence):
		result = originalWords(chars, box, text, confidence)
		try:
			if chars and result and "".join(item[0] for item in chars) == text:
				alternatives = [(index, item[4], item[5]) for index, item in enumerate(chars) if len(item) > 5 and (item[4] or item[5])]
				if alternatives:
					result[0]["alts"] = alternatives
		except (IndexError, TypeError, KeyError):
			logHandler.log.debugWarning("ThaiOCRPerfectMaker: CER monitor could not attach second choices", exc_info=True)
		return result

	engineClass._ctc_detail = ctcDetail
	module._words = words
	module._cerMonitorInstalled = True
	return True


def _choices(vocabulary, scores, skip, limit, floor):
	"""Up to `limit` characters (not the blank, not a space, not `skip`) whose best score is at least `floor`."""
	found = []
	for index in scores.argsort()[::-1][: limit + 2]:
		index = int(index)
		if index == 0 or index == skip or index >= len(vocabulary):
			continue
		score = float(scores[index])
		if score < floor:
			break
		char = vocabulary[index]
		if _isThai(char):
			found.append((char, round(score, 3)))
		if len(found) >= limit:
			break
	return found


def _annotate(vocabulary, p, chars):
	"""Extend every (char, x0, x1, probability) of one line with its second choices and the characters lost before it."""
	ids = p.argmax(1)
	size = len(ids)
	annotated = []
	pending = []
	position = 0
	while position < size:
		end = position + 1
		while end < size and ids[end] == ids[position]:
			end += 1
		current = int(ids[position])
		frames = p[position:end]
		if current == 0:
			if float(frames[:, 0].min()) <= INSERT_BLANK_MAX:
				pending = _choices(vocabulary, frames.max(axis=0), 0, _CHOICES, INSERT_MIN)
		else:
			if len(annotated) >= len(chars):
				return chars
			item = chars[len(annotated)]
			annotated.append(tuple(item[:4]) + (_choices(vocabulary, frames.max(axis=0), current, _CHOICES, SUBSTITUTE_MIN), pending))
			pending = []
		position = end
	if len(annotated) != len(chars):
		return chars
	return annotated


def refineLine(line):
	"""(line, number of changes). The line is returned unchanged unless a second choice spells better."""
	alternatives = _alternativesOf(line)
	if not alternatives or not dictionary.isAvailable():
		return line, 0
	text = line["text"]
	shift = 0
	changes = 0
	current = dictionary.segmentScore(text)
	if current[0] > MAX_UNKNOWN:
		return line, 0
	for index, substitutes, inserts in alternatives:
		position = index + shift
		if position < 0 or position >= len(text):
			continue
		best = None
		for char, probability in substitutes:
			if _sameClass(text[position], char):
				candidate = text[:position] + char + text[position + 1:]
				best = _better(best, candidate, probability, current, False)
		for char, probability in inserts:
			# A repeated letter needs a blank between its two copies, so the same letter next to itself is the model
			# stretching one letter, not a lost one.
			if char == text[position] or (position and char == text[position - 1]):
				continue
			candidate = text[:position] + char + text[position:]
			best = _better(best, candidate, probability, current, True)
		if best is not None:
			text, current, inserted = best[1], best[2], best[3]
			shift += 1 if inserted else 0
			changes += 1
	if not changes:
		return line, 0
	return dict(line, text=text, cerFixes=changes), changes


def _better(best, candidate, probability, current, inserted):
	score = dictionary.segmentScore(candidate)
	if score[0] < current[0] or (score[0] == current[0] and score[1] < current[1] and probability >= MERGE_MIN):
		rank = (score, -probability)
		if best is None or rank < best[0]:
			return (rank, candidate, score, inserted)
	return best


def _alternativesOf(line):
	for word in line.get("words") or ():
		found = word.get("alts")
		if found:
			return found
	return None


def _withoutAlternatives(line):
	words = line.get("words")
	if not words or not any("alts" in word for word in words):
		return line
	return dict(line, words=[{key: value for key, value in word.items() if key != "alts"} for word in words])


def refineLines(lines, apply=True):
	"""(lines, total changes) for a page. The second choices are dropped from the lines either way, so saved progress
	does not grow; with apply False nothing is changed."""
	total = 0
	refined = []
	for line in lines:
		count = 0
		if apply:
			line, count = refineLine(line)
		refined.append(_withoutAlternatives(line))
		total += count
	return refined, total
