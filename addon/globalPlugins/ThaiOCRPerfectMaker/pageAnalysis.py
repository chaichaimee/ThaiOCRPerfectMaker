# pageAnalysis.py

# Measurements taken from the page image for Word output: letter height, stroke weight and underline of every
# line, and ruled tables with the text of their cells. Worker thread only.

import logHandler

_MIN_CELL = 12
_BORDER_PRESENT = 0.6


def _ink(image):
	import cv2

	gray = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
	return cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]


def _bounds(box):
	xs = [int(point[0]) for point in box]
	ys = [int(point[1]) for point in box]
	return max(min(xs), 0), max(min(ys), 0), max(xs), max(ys)


def _describeLine(ink, line):
	import cv2
	import numpy

	left, top, right, bottom = _bounds(line["box"])
	crop = ink[top:bottom, left:right]
	if crop.size == 0:
		return
	rows = (crop > 0).sum(axis=1)
	if rows.max() == 0:
		return
	# The dense band of a line is the body of its letters; marks above and below stay outside it.
	dense = numpy.flatnonzero(rows >= rows.max() * 0.35)
	line["core"] = int(dense[-1] - dense[0] + 1)
	distance = cv2.distanceTransform(crop, cv2.DIST_L2, 3)
	ridge = distance[(distance > 0) & (distance >= cv2.dilate(distance, numpy.ones((3, 3), numpy.uint8)))]
	line["stroke"] = float(ridge.mean() * 2) if ridge.size else 0.0
	height = bottom - top
	below = ink[top + int(height * 0.75):bottom + int(height * 0.3), left:right]
	width = right - left
	if below.size and width > height:
		solid = cv2.morphologyEx(below, cv2.MORPH_OPEN, numpy.ones((1, max(int(width * 0.8), 3)), numpy.uint8))
		line["underline"] = bool(solid.any())


def _positions(mask, axis, minimumShare):
	"""Centres of the ruling lines: columns (axis 0) or rows (axis 1) of the mask that are mostly set."""
	import numpy

	found = numpy.flatnonzero((mask > 0).sum(axis=axis) >= mask.shape[axis] * minimumShare)
	groups = []
	for position in found.tolist():
		if groups and position - groups[-1][-1] <= _MIN_CELL:
			groups[-1].append(position)
		else:
			groups.append([position])
	return [sum(group) // len(group) for group in groups]


def _hasBorder(mask, position, start, end, vertical):
	strip = mask[start:end, max(position - 4, 0):position + 5] if vertical else mask[max(position - 4, 0):position + 5, start:end]
	if strip.size == 0:
		return False
	return (strip > 0).any(axis=1 if vertical else 0).mean() >= _BORDER_PRESENT


def _cells(vertical, horizontal, xs, ys):
	"""(row, column, row span, column span) of every cell; a missing border merges neighbours."""
	taken = set()
	cells = []
	for row in range(len(ys) - 1):
		for column in range(len(xs) - 1):
			if (row, column) in taken:
				continue
			columnSpan = 1
			while column + columnSpan < len(xs) - 1 and not _hasBorder(vertical, xs[column + columnSpan], ys[row], ys[row + 1], True):
				columnSpan += 1
			rowSpan = 1
			while row + rowSpan < len(ys) - 1 and not _hasBorder(horizontal, ys[row + rowSpan], xs[column], xs[column + columnSpan], False):
				rowSpan += 1
			taken.update((r, c) for r in range(row, row + rowSpan) for c in range(column, column + columnSpan))
			cells.append([row, column, rowSpan, columnSpan])
	return cells


def _cellLines(engine, image, ink, box):
	import cv2

	left, top, right, bottom = box
	if right - left < _MIN_CELL or bottom - top < _MIN_CELL or not ink[top:bottom, left:right].any():
		return []
	crop = cv2.copyMakeBorder(image[top:bottom, left:right], 24, 24, 24, 24, cv2.BORDER_CONSTANT, value=(255, 255, 255))
	lines = engine.read(crop)["lines"]
	return [line["text"] for line in sorted(lines, key=lambda line: (_bounds(line["box"])[1], _bounds(line["box"])[0]))]


def _findTables(engine, image, ink):
	import cv2
	import numpy

	height, width = ink.shape
	horizontal = cv2.morphologyEx(ink, cv2.MORPH_OPEN, numpy.ones((1, max(width // 30, 30)), numpy.uint8))
	vertical = cv2.morphologyEx(ink, cv2.MORPH_OPEN, numpy.ones((max(height // 60, 30), 1), numpy.uint8))
	grid = cv2.dilate(horizontal | vertical, numpy.ones((3, 3), numpy.uint8))
	tables = []
	for contour in cv2.findContours(grid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[-2]:
		left, top, boxWidth, boxHeight = cv2.boundingRect(contour)
		if boxWidth < width * 0.2 or boxHeight < height * 0.02:
			continue
		ownVertical = vertical[top:top + boxHeight, left:left + boxWidth]
		ownHorizontal = horizontal[top:top + boxHeight, left:left + boxWidth]
		xs = _positions(ownVertical, 0, 0.25)
		ys = _positions(ownHorizontal, 1, 0.25)
		# A frame around a whole page or a single box is not a table.
		if len(xs) < 2 or len(ys) < 2 or len(xs) + len(ys) < 5:
			continue
		cells = []
		for row, column, rowSpan, columnSpan in _cells(ownVertical, ownHorizontal, xs, ys):
			box = (left + xs[column] + 6, top + ys[row] + 6, left + xs[column + columnSpan] - 5, top + ys[row + rowSpan] - 5)
			cells.append([row, column, rowSpan, columnSpan, _cellLines(engine, image, ink, box)])
		tables.append({"xs": [left + x for x in xs], "ys": [top + y for y in ys], "cells": cells})
	return sorted(tables, key=lambda table: table["ys"][0])


def _markNotes(ink, lines):
	"""Marks the lines printed under a short rule in the lower half of the page as footnotes."""
	import cv2
	import numpy

	height, width = ink.shape
	rules = cv2.morphologyEx(ink, cv2.MORPH_OPEN, numpy.ones((1, max(width // 12, 30)), numpy.uint8))
	found = cv2.findContours(rules, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[-2]
	for left, top, ruleWidth, ruleHeight in map(cv2.boundingRect, found):
		if top < height / 2 or ruleWidth > width * 0.4 or ruleHeight > 8:
			continue
		for line in lines:
			lineLeft, lineTop, _right, lineBottom = _bounds(line["box"])
			# The note starts clear below the rule and at its left edge; the bottom strip holds the page number.
			if lineTop >= top and lineBottom < height * 0.93 and lineLeft < left + width * 0.2:
				line["note"] = True


def analyze(engine, image, lines):
	"""Adds letter measurements to the lines and returns the ruled tables of the page."""
	try:
		ink = _ink(image)
		for line in lines:
			_describeLine(ink, line)
		_markNotes(ink, lines)
		return _findTables(engine, image, ink)
	except Exception:
		logHandler.log.debugWarning("ThaiOCRPerfectMaker: layout measurement failed for a page", exc_info=True)
		return []
