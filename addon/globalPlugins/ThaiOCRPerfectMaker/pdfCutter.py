# pdfCutter.py

# Copies chosen pages of a PDF into a new file with pypdfium2, which the add-on already needs for rendering.

import os


class CutError(Exception):
	"""Raised with a short code: EMPTY (no page selected), RANGE (selection outside the file), OPEN, WRITE."""

	def __init__(self, code):
		super().__init__(code)
		self.code = code


EMPTY = "empty"
RANGE = "range"
OPEN = "open"
WRITE = "write"


def chosenPages(total, mode, first, last, pageList):
	"""Zero-based indexes of the pages named by the settings. first and last are page numbers or 0 for open ends;
	pageList is the ascending list of page numbers, or None. Raises CutError(RANGE) when a page is past the end."""
	if mode == "list":
		numbers = list(pageList or ())
		if not numbers:
			raise CutError(EMPTY)
		if numbers[-1] > total:
			raise CutError(RANGE)
		return [number - 1 for number in numbers]
	start = first or 1
	end = last or total
	if start > total or end < start:
		raise CutError(RANGE)
	return list(range(start - 1, min(end, total)))


def keptPages(total, chosen, keepChosen):
	"""The pages the new file receives: the chosen ones, or every other page."""
	if keepChosen:
		return list(chosen)
	removed = set(chosen)
	kept = [index for index in range(total) if index not in removed]
	if not kept:
		raise CutError(EMPTY)
	return kept


def outputPath(source):
	"""A free name next to the source: name_split.pdf, then name_split_2.pdf and so on."""
	stem = os.path.splitext(source)[0]
	candidate = stem + "_split.pdf"
	number = 2
	while os.path.exists(candidate):
		candidate = "%s_split_%d.pdf" % (stem, number)
		number += 1
	return candidate


def pageCount(source):
	import pypdfium2

	try:
		document = pypdfium2.PdfDocument(source)
	except Exception as error:
		raise CutError(OPEN) from error
	try:
		return len(document)
	finally:
		document.close()


def cut(source, target, indexes):
	"""Writes the pages with these zero-based indexes, in this order, to target."""
	import pypdfium2

	try:
		document = pypdfium2.PdfDocument(source)
	except Exception as error:
		raise CutError(OPEN) from error
	try:
		result = pypdfium2.PdfDocument.new()
		try:
			result.import_pages(document, list(indexes))
			temporary = target + ".part"
			result.save(temporary)
		finally:
			result.close()
		os.replace(temporary, target)
	except CutError:
		raise
	except Exception as error:
		raise CutError(WRITE) from error
	finally:
		document.close()
