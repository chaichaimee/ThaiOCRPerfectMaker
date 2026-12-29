# textFormat.py

import difflib
import re
import statistics
from dataclasses import dataclass, field

# A line that starts a new list entry or heading: bullets, "1." "(2)" "a)" numbering in Arabic or Thai digits, and the
# Thai words for "item", "section", "chapter" and "category" followed by a number.
_NEW_ENTRY = re.compile(
	"^\\s*(?:"
	"[\\-*\u2022\u25cf\u25aa\u2013\u2014]\\s"
	"|[(\\[]?(?:\\d+|[\u0e50-\u0e59]+|[A-Za-z\u0e01-\u0e2e])[.)\\]]"
	"|(?:\u0e02\u0e49\u0e2d|\u0e21\u0e32\u0e15\u0e23\u0e32|\u0e1a\u0e17\u0e17\u0e35\u0e48|\u0e2b\u0e21\u0e27\u0e14)\\s*[\\d\u0e50-\u0e59]"
	")"
)

_FULLWIDTH = {codePoint: codePoint - 0xFEE0 for codePoint in range(0xFF01, 0xFF5F)}
_FULLWIDTH[0x3000] = 0x20
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\ufffd\u00ad"))
_CONTROL = re.compile("[\\x00-\\x08\\x0b-\\x1f\\x7f]")
_SPACE_BEFORE_CLOSING = re.compile("[ \\t]+([,.;:!?)\\]}\u201d\u2019\u0e46])")
_SPACE_AFTER_OPENING = re.compile("([(\\[{\u201c\u2018])[ \\t]+")
_SPACED_ELLIPSIS = re.compile("\\.[ \\t]?\\.[ \\t]?\\.(?:[ \\t]?\\.)*")
_LEADING_JUNK = re.compile("^[\u0e31\u0e34-\u0e3a\u0e47-\u0e4e=~_|\\s]+(?=[\u0e01-\u0e2e])")
_DOTS_ENDING_SPEECH = re.compile("(?<=[\u0e01-\u0e4e])\\.{1,2}(?=[ \\t]?[\u201d\u2019\"'](?![\u0e01-\u0e4e])|[ \\t]?[\u201c\u201d\u2018\u2019\"']+$)")
_EMPTY_QUOTE = re.compile("(?<=\\S)\u201c\u201d")
_OPENING_QUOTE_ENDING_LINE = re.compile("(?<=[.\u2026\u0e01-\u0e4e])\u201c$")
_TWO_DOTS = re.compile("(?<![.\u2026])\\.\\.(?![.\u2026])")
_STRAY_SIGN_BEFORE_QUOTE = re.compile("(?<=[\u0e01-\u0e4e])\u0e2f(?=[\u201c\u2018])")
_OPENING_QUOTES = "([{\u201c\u2018"
_CLOSING_PUNCTUATION = ",.;:!?)]}\u2026\u201d\u2019"
_HAS_LETTER_OR_DIGIT = re.compile("[\u0e01-\u0e2e\u0e50-\u0e59A-Za-z0-9]")
_HAS_THAI_LETTER = re.compile("[\u0e01-\u0e2e]")
_HAS_THAI_OR_WORD = re.compile("[\u0e01-\u0e2eA-Za-z0-9]")

# How far into the page, as a share of its height, a running header or footer can reach, and how close to the edge it
# usually sits (a page number, a title, a scan mark). A tightly cropped scan keeps body text inside the outer share too,
# so position alone never decides.
_HEADER_REACH = 0.14
_FOOTER_REACH = 0.88
_OUTER_TOP = 0.075
_OUTER_BOTTOM = 0.90
_EXTREME_TOP = 0.035
_EXTREME_BOTTOM = 0.965
# Running text is set smaller than the body: its mean row height against the median of the body rows.
_SMALL_TEXT = 0.88
# Minimum empty space, in typical row heights, between running text and the body (measured on a 300 page book:
# running titles 0.87 and more, the first body line of a page 0.6 and less).
_RUNNING_TEXT_GAP = 0.75
# A row that spans at least this share of the body width but holds at most this share of the characters a body line
# of that width holds is a title and a page number set at the two ends of one line.
_SPLIT_ROW_SPAN = 0.8
_SPLIT_ROW_DENSITY = 0.6
# Or the distance between the centers of the two rows is at least this many typical line pitches (the first body line
# after a header is 1.0 pitch away, the line after a header is 1.4 to 1.5).
_RUNNING_TEXT_PITCH = 1.4
# At most this many rows form one header or footer block (a title above a rule, a title next to its page number).
_BLOCK_MAX_ROWS = 2
# A footer made of a number and a few words ("title 19") is shorter than this many characters; longer text is a note.
_NUMBERED_FOOTER_LIMIT = 24
# A row that starts at the left margin of the body, or within a paragraph indent of it, is not pushed out to the side
# the way a centered or right aligned running title is; that alone no longer keeps it (a left aligned title is running
# text too), but it counts as one clue less.
_BODY_ALIGNED_REACH = 3.0
_MIN_ROWS_FOR_RUNNING_TEXT = 6
# The last page of a chapter or a book is often short. From this many rows on it is still checked, but only by the strong
# evidence: the same header as on the other pages of its side, or a title and a page number on one line.
_MIN_ROWS_SHORT_PAGE = 4
_FIRST_LINE_INDENT = 0.8
# A line pushed in further than this (a right aligned running title, for example) is not an ordinary indent.
_MAX_INDENT = 4.0
INDENT_MARK = "  "
_EARLY_LINE_END = 2.2
_PARAGRAPH_GAP = 1.5
_FOOTNOTE_GAP = 1.5
_FOOTNOTE_HEIGHT_SHARE = 0.9
_FOOTNOTE_MIN_TOP = 0.5
_TINY_FRAGMENT_SHARE = 0.45
_DOUBTFUL_STRAY_CONFIDENCE = 0.85


@dataclass
class LayoutOptions:
	keepLineBreaks: bool = True
	blankLines: bool = False
	cleanPunctuation: bool = True
	removeRunningText: bool = False
	runningProfile: object = None
	singleColumn: bool = False
	convertFootnotes: bool = True
	addPageNumbers: bool = True
	markIndents: bool = True
	indentText: str = INDENT_MARK


@dataclass
class Paragraph:
	lines: list = field(default_factory=list)
	indents: list = field(default_factory=list)
	isFootnote: bool = False
	blankBefore: bool = False
	boxes: list = field(default_factory=list)


@dataclass
class PageContent:
	number: int
	paragraphs: list = field(default_factory=list)
	# Size of the read page image in pixels, and the paper size of a PDF page in points.
	width: int = 0
	height: int = 0
	pointSize: tuple = None
	# Word output only: blocks in reading order and the measured lines of the page.
	blocks: list = field(default_factory=list)
	raw: list = field(default_factory=list)


class _Row:
	def __init__(self, text, confidence, left, right, top, bottom):
		self.text = text
		self.confidence = confidence
		self.left = left
		self.right = right
		self.top = top
		self.bottom = bottom

	@property
	def center(self):
		return (self.top + self.bottom) / 2.0

	@property
	def height(self):
		return max(self.bottom - self.top, 1.0)


def _isThai(char):
	return "\u0e00" <= char <= "\u0e7f"


def _curlyQuotes(text):
	"""Straight quotes become opening or closing curly quotes from the characters around them. The recognizer often
	reads a curly quote as a straight one, and a single quote inside a double quote as a second double quote."""
	out = []
	opened = {'"': False, "'": False}
	for index, char in enumerate(text):
		if char not in "\"'":
			out.append(char)
			continue
		previous = out[-1] if out else ""
		following = text[index + 1] if index + 1 < len(text) else ""
		if char == "'" and previous.isascii() and previous.isalpha() and following.isascii() and following.isalpha():
			out.append("\u2019")
			continue
		if not previous or previous.isspace() or previous in _OPENING_QUOTES:
			opening = True
		elif not following or following.isspace() or following in _CLOSING_PUNCTUATION:
			opening = False
		else:
			opening = not opened[char]
		opened[char] = opening
		if char == '"':
			out.append("\u201c" if opening else "\u201d")
		else:
			out.append("\u2018" if opening else "\u2019")
	result = "".join(out)
	result = re.sub("\u201c([ \\t]?)\u201c", "\u201c\\1\u2018", result)
	return re.sub("\u201d([ \\t]?)\u201d", "\u2019\\1\u201d", result)


def cleanLine(text):
	"""Tidies punctuation and special characters of one recognized line."""
	text = text.translate(_FULLWIDTH).translate(_INVISIBLE)
	text = _CONTROL.sub("", text)
	text = _LEADING_JUNK.sub("", text)
	text = _SPACED_ELLIPSIS.sub("...", text)
	text = _TWO_DOTS.sub("...", text)
	text = _curlyQuotes(text)
	text = _DOTS_ENDING_SPEECH.sub("...", text)
	text = _EMPTY_QUOTE.sub("\u201d", text)
	text = _OPENING_QUOTE_ENDING_LINE.sub("\u201d", text)
	text = _STRAY_SIGN_BEFORE_QUOTE.sub("\u201d", text)
	text = _SPACE_BEFORE_CLOSING.sub("\\1", text)
	text = _SPACE_AFTER_OPENING.sub("\\1", text)
	return re.sub("[ \\t]{2,}", " ", text).strip()


def _joinPair(previous, following):
	if previous.endswith("-") and len(previous) > 1 and previous[-2].isalpha() and following[0].islower():
		return previous[:-1] + following
	if _isThai(previous[-1]) and _isThai(following[0]):
		return previous + following
	return previous + " " + following


def joinLines(lines):
	"""Joins the lines of one paragraph into a single line; Thai has no space at a wrapped line end."""
	merged = ""
	for line in lines:
		if not line:
			continue
		merged = _joinPair(merged, line) if merged else line
	return merged


def _geometry(line):
	xs = [point[0] for point in line["box"]]
	ys = [point[1] for point in line["box"]]
	return min(xs), max(xs), min(ys), max(ys)


def _groupByEngineRows(lines):
	order = []
	groups = {}
	for line in lines:
		key = line.get("row", len(order))
		if key not in groups:
			groups[key] = []
			order.append(key)
		groups[key].append(line)
	return [groups[key] for key in order]


def _groupByPosition(lines):
	"""Single column reading: rows follow the vertical position only, so columns can never swap lines."""
	placed = sorted(lines, key=lambda line: (_geometry(line)[2] + _geometry(line)[3]) / 2.0)
	rows = []
	for line in placed:
		_left, _right, top, bottom = _geometry(line)
		if rows:
			rowTop, rowBottom = rows[-1][1], rows[-1][2]
			overlap = min(bottom, rowBottom) - max(top, rowTop)
			if overlap > 0.5 * min(bottom - top, rowBottom - rowTop):
				rows[-1][0].append(line)
				rows[-1][1] = min(rowTop, top)
				rows[-1][2] = max(rowBottom, bottom)
				continue
		rows.append([[line], top, bottom])
	return [sorted(members, key=lambda line: _geometry(line)[0]) for members, _top, _bottom in rows]


_CONTAINED_SHARE = 0.8


def _dropContainedFragments(lines):
	"""A recognized piece that lies inside the box of a longer line is a stray fragment of that line, not text of its own."""
	if len(lines) < 2:
		return lines
	areas = []
	for line in lines:
		left, right, top, bottom = _geometry(line)
		areas.append((left, right, top, bottom, max(right - left, 0) * max(bottom - top, 0)))
	kept = []
	for index, line in enumerate(lines):
		left, right, top, bottom, area = areas[index]
		contained = False
		for other, (otherLeft, otherRight, otherTop, otherBottom, otherArea) in enumerate(areas):
			if other == index or otherArea <= area or len(lines[other]["text"]) <= len(line["text"]):
				continue
			common = max(0, min(right, otherRight) - max(left, otherLeft)) * max(0, min(bottom, otherBottom) - max(top, otherTop))
			if area > 0 and common / area >= _CONTAINED_SHARE:
				contained = True
				break
		if not contained:
			kept.append(line)
	return kept


_SEAM_MIN_LETTERS = 3
_SEAM_GAP = 0.5


def _seamOverlap(accumulated, text):
	"""How many characters at the start of text repeat the end of accumulated; 0 when they do not."""
	for size in range(min(len(text), len(accumulated)), 0, -1):
		if accumulated.endswith(text[:size]) and len(_HAS_THAI_OR_WORD.findall(text[:size])) >= _SEAM_MIN_LETTERS:
			return size
	return 0


def _joinMembers(members, cleaning):
	"""The text of the pieces of one row. A piece whose box touches the one before it and whose first characters repeat
	that piece's last characters is the overlap of two crops of the line; the repeated part is written once."""
	result = ""
	seenTexts = set()
	previousRight = None
	for member in members:
		text = cleanLine(member["text"]) if cleaning else member["text"].strip()
		if not text or text in seenTexts:
			continue
		seenTexts.add(text)
		left, right, top, bottom = _geometry(member)
		if result:
			if previousRight is not None and left < previousRight + _SEAM_GAP * max(bottom - top, 1.0):
				size = _seamOverlap(result, text)
				if size:
					result += text[size:]
					previousRight = max(previousRight, right)
					continue
			result += " " + text
		else:
			result = text
		previousRight = right if previousRight is None else max(previousRight, right)
	return result.strip()


def _makeRows(lines, singleColumn, cleaning):
	groups = _groupByPosition(lines) if singleColumn else _groupByEngineRows(lines)
	rows = []
	for members in groups:
		text = _joinMembers(members, cleaning)
		if not text:
			continue
		bounds = [_geometry(member) for member in members]
		rows.append(
			_Row(
				text,
				min(member["confidence"] for member in members),
				min(bound[0] for bound in bounds),
				max(bound[1] for bound in bounds),
				min(bound[2] for bound in bounds),
				max(bound[3] for bound in bounds),
			)
		)
	return rows


def _dropStrayRows(rows, cleaning):
	if not rows:
		return rows
	typicalHeight = statistics.median(row.height for row in rows)
	kept = []
	for row in rows:
		bare = row.text.replace(" ", "")
		if row.height < typicalHeight * _TINY_FRAGMENT_SHARE and len(bare) <= 3:
			continue
		if cleaning:
			if not _HAS_LETTER_OR_DIGIT.search(row.text):
				continue
			if len(bare) <= 3 and row.confidence < _DOUBTFUL_STRAY_CONFIDENCE and not _HAS_THAI_LETTER.search(row.text):
				continue
		kept.append(row)
	return kept


_PAGE_NUMBER_ONLY = re.compile("^[\\s.\\-\u2013\u2014()\\[\\]]*[0-9\u0e50-\u0e59]{1,4}[\\s.\\-\u2013\u2014()\\[\\]]*$")
_NUMBER_AT_EDGE = re.compile("^[0-9\u0e50-\u0e59]{1,4}[\\s.]|\\s[0-9\u0e50-\u0e59][0-9\u0e50-\u0e59,.()]{0,5}$")
_COUNTED_CHARACTER = re.compile("[\u0e01-\u0e2e0-9\u0e50-\u0e59A-Za-z]")


def _numberKind(text):
	"""2: only a page number, or a mark of at most three letters (an ornament around the number read as letters);
	1: a short line that starts or ends with a number ("title 19"); 0: anything else."""
	text = text.strip()
	if _PAGE_NUMBER_ONLY.match(text) or len(_COUNTED_CHARACTER.findall(text)) <= 3:
		return 2
	if len(text.replace(" ", "")) <= _NUMBERED_FOOTER_LIMIT and _NUMBER_AT_EDGE.search(text):
		return 1
	return 0


class _EdgeBlock:
	"""One or two rows at the top or the bottom of a page that are set apart from the body by empty space."""

	def __init__(self, band, rows):
		self.band = band
		self.rows = rows
		self.left = min(row.left for row in rows)
		self.right = max(row.right for row in rows)
		self.top = min(row.top for row in rows)
		self.bottom = max(row.bottom for row in rows)
		self.text = " ".join(row.text for row in rows)

	@property
	def center(self):
		return (self.top + self.bottom) / 2.0

	@property
	def height(self):
		return sum(row.height for row in self.rows) / len(self.rows)


def _isolatedBlocks(seq, band, pageHeight, minimumGap, minimumDistance):
	"""Walks inward from one edge of the page (seq starts at that edge) and collects up to two blocks of one or two
	rows, each followed by at least minimumGap of empty space, or by a row whose center is at least minimumDistance
	away (a tall line box can hide the empty space). A scan mark at the very edge and a page number just
	above it are two blocks."""
	blocks = []
	index = 0
	while len(blocks) < 2:
		for count in range(1, _BLOCK_MAX_ROWS + 1):
			if index + count >= len(seq):
				return blocks
			chain = seq[index:index + count]
			inner = chain[-1]
			following = seq[index + count]
			if band == 0:
				reaches = inner.center <= _HEADER_REACH * pageHeight
				gap = following.top - inner.bottom
			else:
				reaches = inner.center >= _FOOTER_REACH * pageHeight
				gap = inner.top - following.bottom
			if not reaches:
				return blocks
			if gap >= minimumGap or abs(following.center - inner.center) >= minimumDistance:
				blocks.append(_EdgeBlock(band, chain if band == 0 else chain[::-1]))
				index += count
				break
		else:
			return blocks
	return blocks


def _edgeBlocks(rows, pageHeight, minimumRows=None):
	"""The header blocks and the footer blocks of a page: the first (last) rows of the page that are set apart from
	what follows by at least _RUNNING_TEXT_GAP row heights of empty space. The first body line of a page can be
	followed by a gap too, so this only lists candidates; _runningClues says whether one is running text."""
	if len(rows) < (minimumRows or _MIN_ROWS_FOR_RUNNING_TEXT) or pageHeight <= 0:
		return []
	ordered = sorted(rows, key=lambda row: row.top)
	minimumGap = _RUNNING_TEXT_GAP * statistics.median(row.height for row in ordered)
	pitches = [lower.center - upper.center for upper, lower in zip(ordered, ordered[1:]) if lower.center > upper.center]
	minimumDistance = _RUNNING_TEXT_PITCH * statistics.median(pitches) if pitches else float("inf")
	header = _isolatedBlocks(ordered, 0, pageHeight, minimumGap, minimumDistance)
	footer = _isolatedBlocks(ordered[::-1], 1, pageHeight, minimumGap, minimumDistance)
	taken = {id(row) for block in header for row in block.rows}
	blocks = header + [block for block in footer if not any(id(row) in taken for row in block.rows)]
	# A title at one end and a page number at the other end of the first (last) line is a candidate even when the
	# spacing is too close to call: the body does not start a page with such a line.
	listed = {id(row) for block in blocks for row in block.rows}
	for band, edge in ((0, ordered[0]), (1, ordered[-1])):
		if id(edge) in listed:
			continue
		if (edge.center > _HEADER_REACH * pageHeight) if band == 0 else (edge.center < _FOOTER_REACH * pageHeight):
			continue
		candidate = _EdgeBlock(band, [edge])
		if _numberKind(candidate.text) and _isSplitRow(candidate, [row for row in ordered if row is not edge]):
			blocks.append(candidate)
	return blocks


def _isSplitRow(block, body):
	"""A title at the left and a page number at the right of one line: the row spans the width of the body but holds
	far fewer characters than a body line of that width."""
	if len(body) < 3:
		return False
	lefts = sorted(row.left for row in body)
	rights = sorted(row.right for row in body)
	bodyWidth = rights[(len(rights) * 9) // 10] - lefts[len(lefts) // 10]
	width = block.right - block.left
	if bodyWidth <= 0 or width < _SPLIT_ROW_SPAN * bodyWidth:
		return False
	density = statistics.median(len(row.text.replace(" ", "")) / max(row.right - row.left, 1.0) for row in body)
	characters = sum(len(row.text.replace(" ", "")) for row in block.rows) / len(block.rows)
	return characters / width <= _SPLIT_ROW_DENSITY * density


def _runningClues(block, rows, pageHeight):
	"""How many independent clues say that an isolated edge block is running text, and the kind of its text."""
	own = {id(row) for row in block.rows}
	body = [row for row in rows if id(row) not in own] or rows
	bodyHeight = statistics.median(row.height for row in body)
	typical = statistics.median(row.height for row in rows)
	lefts = sorted(row.left for row in rows)
	indentLimit = lefts[len(lefts) // 10] + _BODY_ALIGNED_REACH * typical
	kind = _numberKind(block.text)
	clues = 0
	if _isSplitRow(block, body):
		clues += 1
	if block.height <= _SMALL_TEXT * bodyHeight:
		clues += 1
	if block.left > indentLimit:
		clues += 1
	share = block.center / pageHeight
	if block.band == 0:
		clues += (share <= _OUTER_TOP) + (share <= _EXTREME_TOP)
	else:
		clues += (share >= _OUTER_BOTTOM) + (share >= _EXTREME_BOTTOM)
	return clues, kind


def _isRunningBlock(block, rows, pageHeight, strict):
	clues, kind = _runningClues(block, rows, pageHeight)
	if block.band == 0:
		return clues + kind >= 2 + (1 if strict else 0)
	# A footnote is small, set apart and near the bottom too, so a footer is recognized by its text: a page number,
	# a number next to a few words, or a mark at the very edge of the page that has every other clue.
	if kind:
		return clues + kind >= 3
	return clues >= 4


# Set by the worker to a function that takes one line of text; it receives numbers only (never the text of a page) for the
# first pages of a job, so a log shows why a header or footer was kept.
trace = None


def _describeEdges(rows, pageHeight, blocks, number):
	ordered = sorted(rows, key=lambda row: row.top)
	typical = statistics.median(row.height for row in ordered)
	pitches = [lower.center - upper.center for upper, lower in zip(ordered, ordered[1:]) if lower.center > upper.center]
	pitch = statistics.median(pitches) if pitches else 0.0
	listed = {id(row) for block in blocks for row in block.rows}
	for band, edge, neighbour in ((0, ordered[0], ordered[1]), (1, ordered[-1], ordered[-2])):
		share = edge.center / pageHeight
		gap = (neighbour.top - edge.bottom) if band == 0 else (edge.top - neighbour.bottom)
		distance = abs(neighbour.center - edge.center)
		own = _EdgeBlock(band, [edge])
		body = [row for row in ordered if row is not edge]
		trace("page %d %s: row at %.3f of the page, %d characters, height %.2f, gap %.2f row heights, %.2f pitches away, split %s, number %d, candidate %s" % (
			number, "top" if band == 0 else "bottom", share, len(edge.text.replace(" ", "")), edge.height / typical,
			gap / typical, distance / pitch if pitch else 0.0, _isSplitRow(own, body), _numberKind(edge.text), id(edge) in listed))


def _dropRunningText(rows, pageHeight, number=0, profile=None):
	"""Removes a running header and a running footer (title, page number).

	A block of rows at the top or the bottom of a page that stands apart from the body is running text when the
	clues add up (smaller type, pushed to the side, close to the page edge, a page number). The left margin does not
	protect it: left pages of a book carry their title and number on the left. The profile of the whole document
	(see buildRunningProfile) accepts a block at once when the same one repeats on the pages of its side, and asks
	for one more clue in a long document that has no repeating header.
	"""
	short = len(rows) < _MIN_ROWS_FOR_RUNNING_TEXT
	blocks = _edgeBlocks(rows, pageHeight, _MIN_ROWS_SHORT_PAGE if short else None)
	if trace is not None and len(rows) >= _MIN_ROWS_SHORT_PAGE and pageHeight > 0:
		_describeEdges(rows, pageHeight, blocks, number)
	dropped = set()
	for block in blocks:
		repeated = profile is not None and profile.repeats(number, block, pageHeight)
		strict = profile is not None and profile.isStrict(number, block.band)
		if short:
			own = {id(row) for row in block.rows}
			accepted = repeated or bool(_numberKind(block.text) and _isSplitRow(block, [row for row in rows if id(row) not in own]))
		else:
			accepted = repeated or _isRunningBlock(block, rows, pageHeight, strict)
		if trace is not None:
			clues, kind = _runningClues(block, rows, pageHeight)
			trace("page %d %s block: clues %d, number %d, repeats in document %s, strict %s -> %s" % (
				number, "top" if block.band == 0 else "bottom", clues, kind, repeated, strict, "removed" if accepted else "kept"))
		if accepted:
			dropped.update(id(row) for row in block.rows)
	return [row for row in rows if id(row) not in dropped]


class RunningProfile:
	"""What a first pass over the whole document learned about its running headers and footers.

	Left and right pages of a book are laid out as mirror images, so pages are grouped by odd and even number. In
	each group, isolated edge blocks that sit at the same height and are anchored to the same side on at least a
	third of the pages are the running text of that group, whatever words they hold (a chapter title, a page number
	that was misread). A long document that has no such block gets a stricter rule for single pages, so a book
	without running text keeps its first and last lines.
	"""

	_HEIGHT_TOLERANCE = 0.02
	_ANCHOR_TOLERANCE = 0.03
	_MIN_PAGES = 3
	_MIN_SHARE = 0.3
	_STRICT_FROM = 8

	def __init__(self):
		self._clusters = {}
		self._sizes = {}

	@staticmethod
	def _signature(block, pageHeight):
		return (block.center / pageHeight, block.left / pageHeight, block.right / pageHeight)

	def _matches(self, cluster, signature):
		center, left, right = signature
		if abs(cluster["center"] - center) > self._HEIGHT_TOLERANCE:
			return False
		anchored = abs(cluster["left"] - left) <= self._ANCHOR_TOLERANCE or abs(cluster["right"] - right) <= self._ANCHOR_TOLERANCE
		middle = abs((cluster["left"] + cluster["right"]) - (left + right)) / 2.0 <= self._ANCHOR_TOLERANCE
		return anchored or middle

	def add(self, number, rows, blocks, pageHeight):
		group = number % 2
		self._sizes[group] = self._sizes.get(group, 0) + 1
		for block in blocks:
			signature = self._signature(block, pageHeight)
			clues, kind = _runningClues(block, rows, pageHeight)
			# A block at the same place on many pages also has to look like running text on its own: a lone line of a
			# footnote sits at the same height on every page that has one, and must not be taken for a footer.
			supported = clues + kind >= 1 if block.band == 0 else kind >= 1 and clues + kind >= 2
			clusters = self._clusters.setdefault((group, block.band), [])
			for cluster in clusters:
				if self._matches(cluster, signature):
					cluster["pages"].add(number)
					cluster["supported"] += 1 if supported else 0
					break
			else:
				clusters.append({"center": signature[0], "left": signature[1], "right": signature[2], "pages": {number}, "supported": 1 if supported else 0})

	def _confirmed(self, cluster, group):
		return len(cluster["pages"]) >= self._needed(group) and cluster["supported"] * 2 >= len(cluster["pages"])

	def _needed(self, group):
		return max(self._MIN_PAGES, int(round(self._MIN_SHARE * self._sizes.get(group, 0))))

	def repeats(self, number, block, pageHeight):
		group = number % 2
		signature = self._signature(block, pageHeight)
		for cluster in self._clusters.get((group, block.band), []):
			if self._confirmed(cluster, group) and self._matches(cluster, signature):
				return True
		return False

	def isStrict(self, number, band):
		group = number % 2
		if self._sizes.get(group, 0) < self._STRICT_FROM:
			return False
		return not any(self._confirmed(cluster, group) for cluster in self._clusters.get((group, band), []))


def _pageRows(lines, options):
	rows = _makeRows(_dropContainedFragments(lines), options.singleColumn, options.cleanPunctuation)
	return _dropStrayRows(rows, options.cleanPunctuation)


def buildRunningProfile(pages, options, excluded=()):
	"""First pass over every page: where do isolated header and footer blocks sit, page after page.
	excluded: ids of lines that are removed anyway (see repeatedRunningLines)."""
	profile = RunningProfile()
	for page in pages:
		if page.height <= 0:
			continue
		rows = _pageRows([line for line in page.lines if id(line) not in excluded], options)
		blocks = _edgeBlocks(rows, page.height)
		if len(rows) >= _MIN_ROWS_FOR_RUNNING_TEXT:
			profile.add(page.number, rows, blocks, page.height)
	return profile


_RUNNING_TOP = 0.07
_RUNNING_BOTTOM = 0.93
_RUNNING_MIN_PAGES = 3
_RUNNING_MIN_DOCUMENT = 6
_RUNNING_MIN_SHARE = 0.15
_RUNNING_SIMILARITY = 0.75
_RUNNING_HEIGHT_TOLERANCE = 0.03
_RUNNING_POSITION_TOLERANCE = 0.02
_RUNNING_SHORT_TEXT = 8


def _consonants(text):
	return "".join(char for char in text if "\u0e01" <= char <= "\u0e2e")


def repeatedRunningLines(pages):
	"""ids of the recognized lines that are running text of the whole document: titles and page numbers.

	The layout of one page cannot tell a title at the left margin from a first line of text. Running text repeats: a
	line in the top or the bottom tenth of a page is running text when a similar line (same consonants, however the
	vowels, the tones or a foreign title next to it were misread) stands at the same height on enough other pages. A short
	line, such as a page number or an ornament that was read as letters, also counts when it repeats at the same place.
	"""
	if len(pages) < _RUNNING_MIN_DOCUMENT:
		return set()
	found = []
	for index, page in enumerate(pages):
		if page.height <= 0:
			continue
		for line in page.lines:
			left, right, top, bottom = _geometry(line)
			height = (top + bottom) / 2.0 / page.height
			if height < _RUNNING_TOP:
				band = 0
			elif height > _RUNNING_BOTTOM:
				band = 1
			else:
				continue
			text = line["text"].strip()
			key = _consonants(text)
			short = len(text.replace(" ", "")) <= _RUNNING_SHORT_TEXT
			found.append((band, index, line, key, short, height, (left + right) / 2.0 / page.height))
	needed = max(_RUNNING_MIN_PAGES, int(round(_RUNNING_MIN_SHARE * len(pages))))
	clusters = []
	for band, index, line, key, short, height, across in found:
		for cluster in clusters:
			if cluster["band"] != band or abs(cluster["height"] - height) > _RUNNING_HEIGHT_TOLERANCE:
				continue
			similar = len(key) >= 3 and len(cluster["key"]) >= 3 and difflib.SequenceMatcher(None, key, cluster["key"]).ratio() >= _RUNNING_SIMILARITY
			samePlace = short and cluster["short"] and abs(cluster["height"] - height) <= _RUNNING_POSITION_TOLERANCE and abs(cluster["across"] - across) <= _RUNNING_POSITION_TOLERANCE * 1.5
			if similar or samePlace:
				cluster["members"].append((index, line))
				break
		else:
			clusters.append({"band": band, "key": key, "short": short, "height": height, "across": across, "members": [(index, line)]})
	running = set()
	for cluster in clusters:
		if len({index for index, _line in cluster["members"]}) >= needed:
			running.update(id(line) for _index, line in cluster["members"])
	return running


def _typicalPitch(rows):
	steps = [second.center - first.center for first, second in zip(rows, rows[1:]) if second.center > first.center]
	if len(steps) >= 3:
		return statistics.median(steps)
	return statistics.median(row.height for row in rows) * 1.2


def _splitFootnotes(rows, pageHeight):
	"""Returns (body rows, footnote rows). Footnotes are the smaller lines after the last wide gap in the lower half."""
	if len(rows) < 5 or pageHeight <= 0:
		return rows, []
	if any(second.center <= first.center for first, second in zip(rows, rows[1:])):
		return rows, []
	pitch = _typicalPitch(rows)
	for start in range(len(rows) - 1, 0, -1):
		if rows[start].top < _FOOTNOTE_MIN_TOP * pageHeight:
			break
		if rows[start].center - rows[start - 1].center < _FOOTNOTE_GAP * pitch:
			continue
		body = rows[:start]
		tail = rows[start:]
		bodyHeight = statistics.median(row.height for row in body)
		tailHeight = statistics.mean(row.height for row in tail)
		if tailHeight < bodyHeight * _FOOTNOTE_HEIGHT_SHARE:
			return body, tail
	return rows, []


def _startsParagraph(previous, current, measures):
	height, pitch, margin, edge = measures
	if current.center <= previous.center:
		return True
	if current.center - previous.center > _PARAGRAPH_GAP * pitch:
		return True
	if current.left - margin > _FIRST_LINE_INDENT * height:
		return True
	if edge - previous.right > _EARLY_LINE_END * height:
		return True
	return _NEW_ENTRY.match(current.text) is not None


def _splitParagraphs(rows, isFootnote):
	if not rows:
		return []
	height = statistics.median(row.height for row in rows)
	lefts = sorted(row.left for row in rows)
	rights = sorted(row.right for row in rows)
	measures = (height, _typicalPitch(rows), lefts[len(lefts) // 5], rights[(len(rights) * 4) // 5])
	margin = measures[2]

	def isIndented(row):
		return _FIRST_LINE_INDENT * height < row.left - margin <= _MAX_INDENT * height

	def box(row):
		return (row.left, row.right, row.top, row.bottom)

	paragraphs = [Paragraph([rows[0].text], [isIndented(rows[0])], isFootnote, boxes=[box(rows[0])])]
	for previous, current in zip(rows, rows[1:]):
		wideGap = current.top - previous.bottom >= height
		if wideGap or _startsParagraph(previous, current, measures):
			paragraphs.append(Paragraph([current.text], [isIndented(current)], isFootnote, wideGap, [box(current)]))
		else:
			paragraphs[-1].lines.append(current.text)
			paragraphs[-1].indents.append(isIndented(current))
			paragraphs[-1].boxes.append(box(current))
	return paragraphs


def buildPage(number, lines, pageHeight, options):
	"""lines: recognized lines of one page (dicts with text, confidence, box and row)."""
	rows = _pageRows(lines, options)
	if options.removeRunningText:
		rows = _dropRunningText(rows, pageHeight, number, options.runningProfile)
	body, notes = _splitFootnotes(rows, pageHeight)
	page = PageContent(number, _splitParagraphs(body, False))
	if notes and options.convertFootnotes:
		page.paragraphs.extend(_splitParagraphs(notes, True))
	return page


def displayLines(paragraph, options):
	"""The lines of a paragraph as they are written out; an indented line starts with the indent text (two spaces or a tab)."""
	mark = options.indentText if options.markIndents else ""
	if options.keepLineBreaks:
		return [mark + line if indented else line for line, indented in zip(paragraph.lines, paragraph.indents)]
	merged = joinLines(paragraph.lines)
	return [mark + merged if paragraph.indents and paragraph.indents[0] else merged]


def paragraphText(paragraph, options):
	return "\n".join(displayLines(paragraph, options))


def renderText(pages, options):
	"""Plain text of the whole result; CRLF so Notepad shows it correctly.

	A page number line is followed by a blank line, and pages are separated by a blank line. A paragraph that follows
	a gap at least as tall as the text is preceded by a blank line even when blank lines between paragraphs are off.
	"""
	blocks = []
	for page in pages:
		body = ""
		for position, paragraph in enumerate(page.paragraphs):
			if position:
				body += "\n\n" if options.blankLines or paragraph.blankBefore else "\n"
			body += paragraphText(paragraph, options)
		parts = []
		if options.addPageNumbers:
			parts.append("Page %d" % page.number)
		if body:
			parts.append(body)
		blocks.append("\n\n".join(parts))
	text = "\n\n".join(block for block in blocks if block)
	return text.replace("\n", "\r\n") + "\r\n"
