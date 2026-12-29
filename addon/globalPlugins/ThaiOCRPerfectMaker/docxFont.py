# docxFont.py

# The Thai document font shipped with the add-on: advance widths for sizing text, and the obfuscated copy that is
# embedded in a Word file.

import os
import struct
import uuid

import logHandler

FONT_NAME = "TH Sarabun New"
_FONT_PATH = os.path.join(os.path.dirname(__file__), "fonts", "THSarabunNew.ttf")
_FONT_KEY = "{9B0C5E2A-4F1D-4C7E-9A35-6D2B8E41F0C3}"
# Used only when the font file cannot be read; a typical advance of this font in ems.
_FALLBACK_ADVANCE = 0.34


def _readTables(data):
	count = struct.unpack_from(">H", data, 4)[0]
	tables = {}
	for index in range(count):
		tag, _checksum, offset, length = struct.unpack_from(">4sIII", data, 12 + 16 * index)
		tables[tag] = (offset, length)
	return tables


def _readCharacterMap(data, offset):
	"""Character code to glyph number from the format 4 subtable, which covers Latin and Thai."""
	for index in range(struct.unpack_from(">H", data, offset + 2)[0]):
		start = offset + struct.unpack_from(">I", data, offset + 8 + 8 * index)[0]
		if struct.unpack_from(">H", data, start)[0] != 4:
			continue
		segments = struct.unpack_from(">H", data, start + 6)[0] // 2
		ends = start + 14
		starts = ends + 2 * segments + 2
		deltas = starts + 2 * segments
		ranges = deltas + 2 * segments
		mapping = {}
		for segment in range(segments):
			last = struct.unpack_from(">H", data, ends + 2 * segment)[0]
			first = struct.unpack_from(">H", data, starts + 2 * segment)[0]
			delta = struct.unpack_from(">H", data, deltas + 2 * segment)[0]
			rangeOffset = struct.unpack_from(">H", data, ranges + 2 * segment)[0]
			for code in range(first, min(last, 0xFFFE) + 1):
				if rangeOffset:
					glyph = struct.unpack_from(">H", data, ranges + 2 * segment + rangeOffset + 2 * (code - first))[0]
					glyph = (glyph + delta) & 0xFFFF if glyph else 0
				else:
					glyph = (code + delta) & 0xFFFF
				if glyph:
					mapping[code] = glyph
		return mapping
	return {}


class Font:
	def __init__(self):
		self.data = b""
		self._advances = {}
		try:
			with open(_FONT_PATH, "rb") as fontFile:
				data = fontFile.read()
			tables = _readTables(data)
			unitsPerEm = struct.unpack_from(">H", data, tables[b"head"][0] + 18)[0]
			metricCount = struct.unpack_from(">H", data, tables[b"hhea"][0] + 34)[0]
			metrics = tables[b"hmtx"][0]
			for code, glyph in _readCharacterMap(data, tables[b"cmap"][0]).items():
				advance = struct.unpack_from(">H", data, metrics + 4 * min(glyph, metricCount - 1))[0]
				self._advances[chr(code)] = advance / unitsPerEm
			self.data = data
		except (OSError, KeyError, struct.error):
			logHandler.log.warning("ThaiOCRPerfectMaker: the bundled Thai font could not be read", exc_info=True)

	def measure(self, text):
		"""Width of text in ems (multiply by the font size)."""
		return sum(self._advances.get(char, _FALLBACK_ADVANCE) for char in text)

	def obfuscated(self):
		"""(font key, bytes) in the form WordprocessingML stores embedded fonts: the first 32 bytes are XORed with the key."""
		key = uuid.UUID(_FONT_KEY).bytes[::-1]
		head = bytes(value ^ key[index % 16] for index, value in enumerate(self.data[:32]))
		return _FONT_KEY, head + self.data[32:]


_font = None


def get():
	global _font
	if _font is None:
		_font = Font()
	return _font
