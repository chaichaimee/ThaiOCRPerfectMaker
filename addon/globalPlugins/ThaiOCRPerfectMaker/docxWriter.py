# docxWriter.py

# Minimal WordprocessingML writer: the add-on has no document library, and a plain paragraph list is all that is needed.

import io
import re
import zipfile
from xml.sax.saxutils import escape

from . import textFormat

_INVALID_XML = re.compile("[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\ud800-\\udfff\\ufffe\\uffff]")
_FONT = "Tahoma"
_BODY_SIZE = 24
_NOTE_SIZE = 20

_CONTENT_TYPES = (
	'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
	'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
	'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
	'<Default Extension="xml" ContentType="application/xml"/>'
	'<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
	'<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
	"</Types>"
)
_ROOT_RELS = (
	'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
	'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
	'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
	"</Relationships>"
)
_DOCUMENT_RELS = (
	'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
	'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
	'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
	"</Relationships>"
)
_STYLES = (
	'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
	'<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
	"<w:docDefaults><w:rPrDefault><w:rPr>"
	'<w:rFonts w:ascii="%(font)s" w:hAnsi="%(font)s" w:cs="%(font)s" w:eastAsia="%(font)s"/>'
	'<w:sz w:val="%(size)d"/><w:szCs w:val="%(size)d"/>'
	'<w:lang w:val="en-US" w:eastAsia="en-US" w:bidi="th-TH"/>'
	"</w:rPr></w:rPrDefault>"
	'<w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault>'
	"</w:docDefaults>"
	'<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
	"</w:styles>"
) % {"font": _FONT, "size": _BODY_SIZE}
_NAMESPACE = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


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


def _run(value, bold=False, size=_BODY_SIZE):
	properties = (
		'<w:rFonts w:ascii="%(font)s" w:hAnsi="%(font)s" w:cs="%(font)s" w:hint="cs"/>' % {"font": _FONT}
		+ ("<w:b/><w:bCs/>" if bold else "")
		+ '<w:sz w:val="%d"/><w:szCs w:val="%d"/><w:cs/><w:lang w:val="th-TH" w:bidi="th-TH"/>' % (size, size)
	)
	tabs = len(value) - len(value.lstrip("\t"))
	return '<w:r><w:rPr>%s</w:rPr>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (properties, "<w:tab/>" * tabs, _text(value[tabs:]))


def _paragraph(runs, spacingAfter):
	return '<w:p><w:pPr><w:spacing w:after="%d"/></w:pPr>%s</w:p>' % (spacingAfter, runs)


def _body(pages, options):
	after = 200 if options.blankLines else 0
	parts = []
	for page in pages:
		if options.addPageNumbers:
			parts.append(_paragraph(_run("Page %d" % page.number, bold=True), after))
		for paragraph in page.paragraphs:
			size = _NOTE_SIZE if paragraph.isFootnote else _BODY_SIZE
			runs = "<w:r><w:br/></w:r>".join(_run(line, size=size) for line in textFormat.displayLines(paragraph, options))
			parts.append(_paragraph(runs, after))
	if not parts:
		parts.append(_paragraph("", 0))
	return "".join(parts)


def buildDocx(pages, options):
	"""Returns the bytes of a .docx file holding the recognized pages."""
	document = (
		'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
		"<w:document %s><w:body>%s"
		'<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr>'
		"</w:body></w:document>"
	) % (_NAMESPACE, _body(pages, options))
	buffer = io.BytesIO()
	with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as package:
		package.writestr("[Content_Types].xml", _CONTENT_TYPES)
		package.writestr("_rels/.rels", _ROOT_RELS)
		package.writestr("word/document.xml", document)
		package.writestr("word/_rels/document.xml.rels", _DOCUMENT_RELS)
		package.writestr("word/styles.xml", _STYLES)
	return buffer.getvalue()
