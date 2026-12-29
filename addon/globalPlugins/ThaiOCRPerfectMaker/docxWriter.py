# docxWriter.py

# Minimal WordprocessingML writer. Each page of the source becomes one section of the same paper size, and every
# recognized line is placed where it was on that page, so line count, wrapping and page breaks are kept.

import io
import re
import statistics
import zipfile
from xml.sax.saxutils import escape

from . import docxFont

_INVALID_XML = re.compile("[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\ud800-\\udfff\\ufffe\\uffff]")
_FONT = docxFont.FONT_NAME

_A4 = (11906, 16838)
_A4_SNAP = 240
_MAX_PAGE = 31680
_MIN_PAGE = 1440
_DEFAULT_SIZE = 16.0
# Letter height against the body text from which a line is another size, and stroke weight from which it is bold.
_LARGER = 1.22
_SMALLER = 0.84
_BOLD = 1.28
_HEADER_ZONE = 0.085
_FOOTER_ZONE = 0.915
_MIN_SIZE = 8.0
_MAX_SIZE = 72.0
# The text detector draws its box a little around the ink; this share of the box height is removed from each side.
_BOX_PADDING = 0.05
# A line is this many times the font size high when the page gives no spacing to measure.
_LINE_HEIGHT = 1.35
_MIN_LINE_HEIGHT = 1.05
# Lines with fewer characters are too short to tell the font size.
_SIZING_LENGTH = 20
# A page whose size differs from the document by less than this share uses the document size.
_SAME_SIZE_SHARE = 0.04
_MIN_SCALE = 66
_MAX_SCALE = 104

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
_HEADER = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
_NAMESPACE = 'xmlns:w="%s" xmlns:r="%s"' % (_W, _R)

_CONTENT_TYPES = (
	_HEADER
	+ '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
	'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
	'<Default Extension="xml" ContentType="application/xml"/>'
	'<Default Extension="odttf" ContentType="application/vnd.openxmlformats-officedocument.obfuscatedFont"/>'
	'<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
	'<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
	'<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
	'<Override PartName="/word/fontTable.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.fontTable+xml"/>'
	"</Types>"
)


def _relationships(*entries):
	items = "".join(
		'<Relationship Id="rId%d" Type="%s/%s" Target="%s"/>' % (index, _R, kind, target)
		for index, (kind, target) in enumerate(entries, 1)
	)
	return _HEADER + '<Relationships xmlns="%s">%s</Relationships>' % (_RELS, items)


_STYLE_DEFINITIONS = (
	# (id, name, paragraph properties, run properties)
	("Heading1", "heading 1", '<w:keepNext/><w:jc w:val="center"/><w:outlineLvl w:val="0"/>', "<w:b/><w:bCs/>"),
	("Heading2", "heading 2", '<w:keepNext/><w:outlineLvl w:val="1"/>', "<w:b/><w:bCs/>"),
	("Header", "header", "", ""),
	("Footer", "footer", "", ""),
	("FootnoteText", "footnote text", "", ""),
)


def _sizeXml(size):
	halfPoints = int(round(size * 2))
	return '<w:sz w:val="%d"/><w:szCs w:val="%d"/>' % (halfPoints, halfPoints)


def _styles(size, noteSize):
	items = []
	for identifier, name, paragraph, run in _STYLE_DEFINITIONS:
		if identifier == "FootnoteText":
			run = _sizeXml(noteSize)
		items.append(
			'<w:style w:type="paragraph" w:styleId="%s"><w:name w:val="%s"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>'
			"<w:pPr>%s</w:pPr><w:rPr>%s</w:rPr></w:style>" % (identifier, name, paragraph, run)
		)
	borders = "".join('<w:%s w:val="single" w:sz="4" w:space="0" w:color="000000"/>' % side for side in ("top", "left", "bottom", "right", "insideH", "insideV"))
	return (
		_HEADER
		+ '<w:styles xmlns:w="%s">' % _W
		+ "<w:docDefaults><w:rPrDefault><w:rPr>"
		+ '<w:rFonts w:ascii="%(font)s" w:hAnsi="%(font)s" w:cs="%(font)s" w:eastAsia="%(font)s"/>' % {"font": _FONT}
		+ _sizeXml(size)
		+ '<w:lang w:val="en-US" w:eastAsia="en-US" w:bidi="th-TH"/></w:rPr></w:rPrDefault>'
		+ '<w:pPrDefault><w:pPr><w:spacing w:before="0" w:after="0"/></w:pPr></w:pPrDefault></w:docDefaults>'
		+ '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/><w:pPr><w:widowControl w:val="0"/></w:pPr></w:style>'
		+ "".join(items)
		+ '<w:style w:type="table" w:styleId="TableGrid"><w:name w:val="Table Grid"/><w:tblPr><w:tblBorders>%s</w:tblBorders></w:tblPr></w:style>' % borders
		+ "</w:styles>"
	)


_SETTINGS = (
	_HEADER
	+ '<w:settings xmlns:w="%s">' % _W
	+ "<w:embedTrueTypeFonts/>"
	'<w:compat><w:applyBreakingRules/><w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat>'
	"</w:settings>"
)


_SARA_AM = re.compile("\u0e4d([\u0e48-\u0e4b]?)\u0e32")
_MARK_RUN = re.compile("[\u0e31\u0e34-\u0e3a\u0e47-\u0e4e]{2,}")
_NIKHAHIT = "\u0e4d"
_TONE_AND_SIGNS = "\u0e48\u0e49\u0e4a\u0e4b\u0e4c\u0e4e"


def _markRank(mark):
	if mark == _NIKHAHIT:
		return 2
	return 1 if mark in _TONE_AND_SIGNS else 0


def _orderMarks(match):
	"""Marks after one letter in the order Word expects (vowel, tone, nikhahit), identical repeats dropped.
	Marks in any other order are drawn floating beside the letter instead of on it."""
	ordered = sorted(match.group(0), key=_markRank)
	return "".join(mark for index, mark in enumerate(ordered) if index == 0 or mark != ordered[index - 1])


def _thaiSafe(value):
	return _MARK_RUN.sub(_orderMarks, _SARA_AM.sub("\\1\u0e33", value))


def _text(value):
	return escape(_INVALID_XML.sub("", _thaiSafe(value)))


class _Line:
	def __init__(self, text, box, indented, isFootnote, startsParagraph, raw):
		self.text = text.strip()
		self.left, self.right, self.top, self.bottom = box
		self.indented = indented
		self.isFootnote = isFootnote
		self.startsParagraph = startsParagraph
		members = [
			item for item in raw
			if self.left <= sum(point[0] for point in item["box"]) / 4.0 <= self.right
			and self.top <= sum(point[1] for point in item["box"]) / 4.0 <= self.bottom
		]
		cores = [item["core"] for item in members if item.get("core")]
		strokes = [item["stroke"] for item in members if item.get("stroke")]
		self.core = statistics.median(cores) if cores else 0
		self.stroke = statistics.median(strokes) if strokes else 0
		self.underline = bool(members) and all(item.get("underline") for item in members)
		self.isNote = any(item.get("note") for item in members)
		self.style = ""
		self.align = ""
		self.size = 0
		self.bold = False

	@property
	def center(self):
		return (self.top + self.bottom) / 2.0

	@property
	def height(self):
		return max(self.bottom - self.top, 1.0)


class _Page:
	"""One source page measured in twips (1/20 point)."""

	def __init__(self, content):
		def lines(paragraphs):
			return [
				_Line(text, box, indented, paragraph.isFootnote, position == 0, content.raw)
				for paragraph in paragraphs
				for position, (text, box, indented) in enumerate(zip(paragraph.lines, paragraph.boxes, paragraph.indents))
			]

		blocks = content.blocks or [("flow", content.paragraphs)]
		self.blocks = []
		self.lines = []
		tables = []
		for kind, value in blocks:
			if kind == "flow":
				value = lines(value)
				self.lines.extend(value)
			elif kind == "columns":
				value = [lines(column) for column in value]
				for column in value:
					self.lines.extend(column)
			else:
				tables.append(value)
			self.blocks.append((kind, value))
		rights = [line.right for line in self.lines] + [table["xs"][-1] for table in tables]
		pixelWidth = content.width or max(rights, default=1000) * 1.1
		pixelHeight = content.height or pixelWidth * _A4[1] / _A4[0]
		self.width, self.height = _paperSize(content.pointSize, pixelWidth, pixelHeight)
		self.scaleX = self.width / pixelWidth
		self.scaleY = self.height / pixelHeight
		self.size = _DEFAULT_SIZE
		self.noteSize = _DEFAULT_SIZE
		self.pitch = 0
		body = [line for line in self.lines if not line.isFootnote and not self.isHeader(line) and not self.isFooter(line)]
		lefts = sorted([self.inkLeft(line) for line in body] + [table["xs"][0] * self.scaleX for table in tables])
		ends = [self.inkRight(line) for line in body] + [table["xs"][-1] * self.scaleX for table in tables]
		self.left = lefts[len(lefts) // 10] if lefts else 1440
		self.right = max(ends) if ends else self.width - 1440
		tops = [line.center * self.scaleY for line in self.lines] + [table["ys"][0] * self.scaleY for table in tables]
		self.top = min(tops) if tops else 1440

	def isHeader(self, line):
		return line.center * self.scaleY < self.height * _HEADER_ZONE

	def isFooter(self, line):
		return line.center * self.scaleY > self.height * _FOOTER_ZONE

	def inkWidth(self, line):
		return max(line.right - line.left - 2 * _BOX_PADDING * line.height, 1.0) * self.scaleX

	def inkLeft(self, line):
		return (line.left + _BOX_PADDING * line.height) * self.scaleX

	def inkRight(self, line):
		return (line.right - _BOX_PADDING * line.height) * self.scaleX


def _paperSize(pointSize, pixelWidth, pixelHeight):
	"""The page size of a PDF is used as it is. An image has no paper size: it gets the A4 width and its own shape."""
	if pointSize:
		width, height = int(round(pointSize[0] * 20)), int(round(pointSize[1] * 20))
	elif pixelWidth <= pixelHeight:
		width, height = _A4[0], int(round(_A4[0] * pixelHeight / pixelWidth))
	else:
		width, height = _A4[1], int(round(_A4[1] * pixelHeight / pixelWidth))
	for paper in (_A4, _A4[::-1]):
		if abs(width - paper[0]) <= _A4_SNAP and abs(height - paper[1]) <= _A4_SNAP:
			return paper
	return max(_MIN_PAGE, min(width, _MAX_PAGE)), max(_MIN_PAGE, min(height, _MAX_PAGE))


def _fittedSize(page, lines, font):
	"""Font size in points at which the lines are as wide as printed, or None without a long enough line."""
	sizes = []
	for line in lines:
		if len(line.text) < _SIZING_LENGTH:
			continue
		ems = font.measure(_thaiSafe(line.text))
		if ems > 0:
			sizes.append(page.inkWidth(line) / 20.0 / ems)
	return statistics.median(sizes) if sizes else None


def _roundSize(size):
	return max(_MIN_SIZE, min(round(size * 2) / 2.0, _MAX_SIZE))


def _chooseSizes(pages, font):
	"""One body size for the whole document, except on pages that are clearly printed in another size."""
	fitted = [_fittedSize(page, [line for line in page.lines if not line.isFootnote], font) for page in pages]
	known = [size for size in fitted if size]
	common = statistics.median(known) if known else None
	for page, size in zip(pages, fitted):
		if common and (not size or abs(size - common) <= common * _SAME_SIZE_SHARE):
			size = common
		if not size:
			heights = [line.height * page.scaleY / 20.0 for line in page.lines]
			size = statistics.median(heights) * 0.8 if heights else _DEFAULT_SIZE
		page.size = _roundSize(size)
		note = _fittedSize(page, [line for line in page.lines if line.isFootnote], font)
		page.noteSize = _roundSize(min(note or page.size * 0.8, page.size))


def _pitch(page):
	"""Usual distance between the lines of a page in twips."""
	body = [line for line in page.lines if not line.isFootnote]
	steps = []
	for first, second in zip(body, body[1:]):
		step = second.center - first.center
		if 0 < step < 2.5 * max(first.height, second.height):
			steps.append(step)
	lowest = page.size * 20 * _MIN_LINE_HEIGHT
	if not steps:
		return page.size * 20 * _LINE_HEIGHT
	return max(statistics.median(steps) * page.scaleY, lowest)


def _classify(pages, font):
	"""Gives every line its style, size, weight and alignment."""
	body = [line for page in pages for line in page.lines if not line.isFootnote and line.core]
	core = statistics.median(line.core for line in body) if body else 0
	strokes = [line.stroke for line in body if line.stroke]
	stroke = statistics.median(strokes) if strokes else 0
	for page in pages:
		middle = (page.left + page.right) / 2.0
		width = max(page.right - page.left, 1.0)
		for line in page.lines:
			line.size = page.noteSize if line.isFootnote else page.size
			ratio = line.core / core if core and line.core else 1.0
			narrow = page.inkWidth(line) < width * 0.75
			centred = narrow and abs((page.inkLeft(line) + page.inkRight(line)) / 2.0 - middle) < width * 0.04
			edge = page.isHeader(line) or (page.isFooter(line) and (not (line.isFootnote or line.isNote) or len(line.text) <= 6))
			if (line.isFootnote or line.isNote) and not edge:
				line.style = "FootnoteText"
				continue
			if stroke and line.core:
				# Heavier strokes than the letter size explains mean bold.
				line.bold = line.stroke / stroke >= _BOLD * max(ratio, 1.0) ** 0.8
			# Tone marks make the letter height of a short line uncertain, so a body line changes size only with a
			# second sign of a title, or when the difference is large.
			if (edge and (ratio >= _LARGER or ratio <= _SMALLER)) or (ratio >= _LARGER and (centred or line.bold)):
				fitted = _fittedSize(page, [line], font) if len(line.text) >= _SIZING_LENGTH else None
				line.size = _roundSize(fitted or round(page.size * ratio))
			atRight = narrow and page.inkRight(line) > page.right - width * 0.03 and page.inkLeft(line) > middle
			if edge:
				line.style = "Header" if page.isHeader(line) else "Footer"
				line.size = max(line.size, page.size * 0.75)
				line.align = "center" if centred else ("right" if page.inkRight(line) > middle + width * 0.3 else "")
			elif line.size >= page.size * _LARGER and len(line.text) < 80:
				line.style = "Heading1" if centred else "Heading2"
				line.align = "center" if centred else ""
			elif centred:
				line.align = "center"
			elif atRight:
				line.align = "right"


def _run(value, line, font, scale=100, tabbed=False):
	properties = (
		'<w:rFonts w:ascii="%(font)s" w:hAnsi="%(font)s" w:cs="%(font)s" w:hint="cs"/>' % {"font": _FONT}
		# Headings are bold by style; a heading printed in regular weight switches it off.
		+ ("<w:b/><w:bCs/>" if line.bold else ('<w:b w:val="0"/><w:bCs w:val="0"/>' if line.style.startswith("Heading") else ""))
		+ ('<w:w w:val="%d"/>' % scale if scale != 100 else "")
		+ _sizeXml(line.size)
		+ ('<w:u w:val="single"/>' if line.underline else "")
		+ '<w:cs/><w:lang w:val="th-TH" w:bidi="th-TH"/>'
	)
	return '<w:r><w:rPr>%s</w:rPr>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (properties, "<w:tab/>" if tabbed else "", _text(value))


class _Placed:
	def __init__(self, line, indent, pitch, before):
		self.line = line
		self.indent = indent
		self.pitch = pitch
		self.before = before


def _place(page, lines, origin, cursor, shrink):
	"""Gives every line its indent from origin, its line height and the space above it; returns (placed, new cursor)."""
	placed = []
	for line in lines:
		size = page.noteSize if line.style == "FootnoteText" else line.size
		line.size = size
		height = max(page.pitch * size / page.size, size * 20 * _MIN_LINE_HEIGHT) * shrink
		indent = 0 if line.align else max(0, int(round(page.inkLeft(line) - origin)))
		if indent < line.height * page.scaleX * 0.6:
			indent = 0
		before = line.center * page.scaleY - height / 2.0 - cursor
		if before < height * 0.25 or shrink < 1:
			before = 0
		placed.append(_Placed(line, indent, int(round(height)), int(before)))
		cursor += int(before) + int(round(height))
	return placed, cursor


def _groups(placed, tolerance):
	"""Lines that can share one Word paragraph."""
	def look(item):
		return (item.line.style, item.line.align, item.line.size, item.line.bold, item.line.isFootnote, item.pitch)

	groups = []
	for item in placed:
		group = groups[-1] if groups else None
		if (
			group is not None and not item.line.startsParagraph and not item.before and look(item) == look(group[0])
			and (len(group) == 1 or abs(item.indent - group[1].indent) <= tolerance)
		):
			group.append(item)
		else:
			groups.append([item])
	return groups


def _paragraphXml(group, page, options, font, textWidth, pageBreak):
	first = group[0]
	size = first.line.size
	rest = group[1].indent if len(group) > 1 else first.indent
	mark = options.indentText if options.markIndents and first.line.indented and not first.line.align else ""
	tabs, indentation, tabbed, prefix = "", "", False, ""
	firstIndent = first.indent
	if mark == "\t" and firstIndent > rest:
		tabbed = True
		tabs = '<w:tabs><w:tab w:val="left" w:pos="%d"/></w:tabs>' % firstIndent
		firstIndent = rest
	elif mark:
		prefix = mark.replace("\t", " ")
		firstIndent = max(0, firstIndent - int(font.measure(prefix) * size * 20))
		rest = rest if len(group) > 1 else firstIndent
	offset = firstIndent - rest
	if rest or offset:
		indentation = '<w:ind w:left="%d" w:%s="%d"/>' % (rest, "firstLine" if offset >= 0 else "hanging", abs(offset))
	runs = []
	for position, item in enumerate(group):
		text = (prefix if position == 0 else "") + item.line.text
		natural = font.measure(_thaiSafe(text)) * size * 20
		scale = 100
		if natural > 0:
			printed = page.inkWidth(item.line) + (font.measure(prefix) * size * 20 if position == 0 else 0)
			available = textWidth - (item.indent if position else max(first.indent, rest))
			scale = max(_MIN_SCALE, min(int(min(printed, available) * 100 / natural), _MAX_SCALE))
			if 98 <= scale <= 102:
				scale = 100
		runs.append(_run(text, item.line, font, scale, tabbed and position == 0))
	properties = (
		('<w:pStyle w:val="%s"/>' % first.line.style if first.line.style else "")
		+ ("<w:pageBreakBefore/>" if pageBreak else "")
		+ tabs
		+ '<w:spacing w:before="%d" w:after="0" w:line="%d" w:lineRule="exact"/>' % (first.before, first.pitch)
		+ indentation
		+ ('<w:jc w:val="%s"/>' % first.line.align if first.line.align else "")
	)
	return "<w:p><w:pPr>%s</w:pPr>%s</w:p>" % (properties, "<w:r><w:br/></w:r>".join(runs))


def _lines(page, placed, options, font, textWidth, pageBreak=False):
	return [
		_paragraphXml(group, page, options, font, textWidth, pageBreak and index == 0)
		for index, group in enumerate(_groups(placed, page.pitch * 0.4))
	]


def _cell(width, content, properties=""):
	return '<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/>%s</w:tcPr>%s</w:tc>' % (width, properties, content or "<w:p/>")


def _tableXml(widths, rows, indent, margin, style=""):
	return (
		'<w:tbl><w:tblPr>%s<w:tblW w:w="%d" w:type="dxa"/><w:tblInd w:w="%d" w:type="dxa"/><w:tblLayout w:type="fixed"/>'
		'<w:tblCellMar><w:left w:w="%d" w:type="dxa"/><w:right w:w="%d" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>%s</w:tblGrid>%s</w:tbl>'
		% (style, sum(widths), indent, margin, margin, "".join('<w:gridCol w:w="%d"/>' % width for width in widths), "".join(rows))
	)


def _columnsXml(page, columns, options, font, cursor, textWidth, shrink):
	"""Side by side columns as a table without borders, so the document stays one section."""
	columns = [column for column in columns if column]
	starts = [int(min(page.inkLeft(line) for line in column)) for column in columns]
	starts[0] = min(starts[0], int(page.left))
	ends = starts[1:] + [int(page.left) + textWidth]
	widths = [max(end - start, 200) for start, end in zip(starts, ends)]
	cells = []
	lowest = cursor
	for column, start, width in zip(columns, starts, widths):
		placed, end = _place(page, column, start, cursor, shrink)
		lowest = max(lowest, end)
		cells.append(_cell(width, "".join(_lines(page, placed, options, font, width))))
	return _tableXml(widths, ["<w:tr>%s</w:tr>" % "".join(cells)], max(0, int(starts[0] - page.left)), 0), lowest


def _gridXml(page, table, options, font):
	xs, ys = table["xs"], table["ys"]
	widths = [max(int((right - left) * page.scaleX), 200) for left, right in zip(xs, xs[1:])]
	owners = {}
	for cell in table["cells"]:
		for row in range(cell[0], cell[0] + cell[2]):
			owners[(row, cell[1])] = cell
	rows = []
	for row in range(len(ys) - 1):
		cells = []
		column = 0
		while column < len(widths):
			rowIndex, columnIndex, rowSpan, columnSpan, texts = owners.get((row, column), [row, column, 1, 1, []])
			properties = '<w:gridSpan w:val="%d"/>' % columnSpan if columnSpan > 1 else ""
			content = ""
			if rowSpan > 1:
				properties += '<w:vMerge w:val="restart"/>' if rowIndex == row else "<w:vMerge/>"
			if rowIndex == row and texts:
				line = _Line(texts[0], (0, 1, 0, 1), False, False, True, [])
				line.size = page.size
				content = "<w:p>%s</w:p>" % "<w:r><w:br/></w:r>".join(_run(text, line, font) for text in texts)
			cells.append(_cell(sum(widths[column:column + columnSpan]), content, properties))
			column += columnSpan
		height = int((ys[row + 1] - ys[row]) * page.scaleY)
		rows.append('<w:tr><w:trPr><w:trHeight w:val="%d"/></w:trPr>%s</w:tr>' % (height, "".join(cells)))
	indent = max(0, int(xs[0] * page.scaleX - page.left))
	return _tableXml(widths, rows, indent, 60, '<w:tblStyle w:val="TableGrid"/>')


def _spacer(before, pageBreak=False, extra=""):
	return (
		'<w:p><w:pPr>%s<w:spacing w:before="%d" w:after="0" w:line="40" w:lineRule="exact"/>%s</w:pPr></w:p>'
		% ("<w:pageBreakBefore/>" if pageBreak else "", max(before, 0), extra)
	)


def _pageXml(page, options, font, marginTop, textWidth, pageBreak, shrink=1.0):
	"""(xml, bottom of the content in twips) of one page."""
	parts = []
	cursor = marginTop
	noted = False
	for kind, value in page.blocks:
		start = not parts and pageBreak
		if kind == "flow":
			note = next((index for index, line in enumerate(value) if line.style == "FootnoteText"), None)
			if note is not None and not noted:
				noted = True
				placed, cursor = _place(page, value[:note], page.left, cursor, shrink)
				parts.extend(_lines(page, placed, options, font, textWidth, start))
				# The short rule above the footnotes.
				gap = int(value[note].top * page.scaleY - cursor - 120)
				border = '<w:pBdr><w:bottom w:val="single" w:sz="4" w:space="1" w:color="000000"/></w:pBdr><w:ind w:right="%d"/>' % int(textWidth * 0.75)
				parts.append(_spacer(gap, not parts and pageBreak, border))
				cursor += max(gap, 0) + 60
				value, start = value[note:], False
			placed, cursor = _place(page, value, page.left, cursor, shrink)
			parts.extend(_lines(page, placed, options, font, textWidth, start))
			continue
		top = (min(line.top for column in value for line in column) if kind == "columns" else value["ys"][0]) * page.scaleY
		# A table cannot carry a page break or spacing, so a small paragraph does.
		parts.append(_spacer(int(top - cursor) if not shrink < 1 else 0, start))
		cursor = max(cursor, top)
		if kind == "columns":
			xml, cursor = _columnsXml(page, value, options, font, cursor, textWidth, shrink)
		else:
			xml = _gridXml(page, value, options, font)
			cursor = max(cursor, value["ys"][-1] * page.scaleY)
		parts.append(xml)
	if not parts:
		parts.append(_spacer(0, pageBreak))
	return "".join(parts), cursor


def _sectionXml(pages, options, font):
	"""(body, section properties) of consecutive pages printed on the same paper."""
	first = pages[0]
	lefts = [page.left for page in pages]
	marginLeft = max(0, int(statistics.median(lefts)))
	textWidth = int(max(page.right - page.left for page in pages) + first.width * 0.02)
	textWidth = min(textWidth, first.width - marginLeft)
	marginRight = max(0, first.width - marginLeft - textWidth)
	marginTop = max(0, int(min(page.top - page.pitch / 2.0 for page in pages)))
	marginBottom = 0
	lowest = 0
	parts = []
	for index, page in enumerate(pages):
		xml, end = _pageXml(page, options, font, marginTop, textWidth, index > 0)
		if end > page.height - page.pitch / 4.0:
			# Crowded pages are tightened so that each still fits on one sheet.
			share = max(0.7, (page.height - marginTop - page.pitch / 2.0) / (end - marginTop))
			xml, end = _pageXml(page, options, font, marginTop, textWidth, index > 0, share)
		lowest = max(lowest, end)
		parts.append(xml)
	marginBottom = max(0, min(720, int(first.height - lowest - first.pitch)))
	orientation = ' w:orient="landscape"' if first.width > first.height else ""
	section = (
		'<w:sectPr><w:type w:val="nextPage"/><w:pgSz w:w="%d" w:h="%d"%s/>'
		'<w:pgMar w:top="%d" w:right="%d" w:bottom="%d" w:left="%d" w:header="0" w:footer="0" w:gutter="0"/></w:sectPr>'
		% (first.width, first.height, orientation, marginTop, marginRight, marginBottom, marginLeft)
	)
	return "".join(parts), section


def _fontTable(embedded, key):
	embed = '<w:embedRegular r:id="rId1" w:fontKey="%s"/>' % key if embedded else ""
	return (
		_HEADER
		+ '<w:fonts %s><w:font w:name="%s"><w:panose1 w:val="020B0500040200020003"/><w:charset w:val="00"/>'
		'<w:family w:val="swiss"/><w:pitch w:val="variable"/>%s</w:font></w:fonts>'
	) % (_NAMESPACE, _FONT, embed)


def buildDocx(pages, options):
	"""Returns the bytes of a .docx file holding the recognized pages. The document has one section unless the paper
	size changes inside it."""
	font = docxFont.get()
	measured = [_Page(content) for content in pages] or [_Page(_EmptyPage())]
	_chooseSizes(measured, font)
	for page in measured:
		page.pitch = _pitch(page)
	_classify(measured, font)
	runs = []
	for page in measured:
		if runs and (runs[-1][0].width, runs[-1][0].height) == (page.width, page.height):
			runs[-1].append(page)
		else:
			runs.append([page])
	parts = []
	section = ""
	for index, group in enumerate(runs):
		body, section = _sectionXml(group, options, font)
		parts.append(body)
		if index < len(runs) - 1:
			parts.append("<w:p><w:pPr>%s</w:pPr></w:p>" % section)
	document = _HEADER + "<w:document %s><w:body>%s%s</w:body></w:document>" % (_NAMESPACE, "".join(parts), section)
	sizes = sorted(page.size for page in measured)
	notes = sorted(page.noteSize for page in measured)
	key, fontBytes = font.obfuscated()
	embedded = bool(font.data)
	buffer = io.BytesIO()
	with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as package:
		package.writestr("[Content_Types].xml", _CONTENT_TYPES)
		package.writestr("_rels/.rels", _relationships(("officeDocument", "word/document.xml")))
		package.writestr("word/document.xml", document)
		package.writestr(
			"word/_rels/document.xml.rels",
			_relationships(("styles", "styles.xml"), ("settings", "settings.xml"), ("fontTable", "fontTable.xml")),
		)
		package.writestr("word/styles.xml", _styles(sizes[len(sizes) // 2], notes[len(notes) // 2]))
		package.writestr("word/settings.xml", _SETTINGS)
		package.writestr("word/fontTable.xml", _fontTable(embedded, key))
		if embedded:
			package.writestr("word/_rels/fontTable.xml.rels", _relationships(("font", "fonts/font1.odttf")))
			package.writestr("word/fonts/font1.odttf", fontBytes)
	return buffer.getvalue()


class _EmptyPage:
	paragraphs = blocks = raw = ()
	width = height = 0
	pointSize = None
