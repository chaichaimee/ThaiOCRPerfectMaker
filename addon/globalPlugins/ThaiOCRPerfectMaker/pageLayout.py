# pageLayout.py

# Splits a page into blocks in reading order for Word output: running text, side by side columns and tables.

import dataclasses
import statistics

from . import textFormat

_WIDE_LINE_SHARE = 0.6
_MIN_COLUMN_LINES = 3
_MIN_COLUMN_SHARE = 0.2


def _bounds(line):
	xs = [point[0] for point in line["box"]]
	ys = [point[1] for point in line["box"]]
	return min(xs), min(ys), max(xs), max(ys)


def _columnsOf(lines, textWidth):
	"""The lines as columns from left to right, or None when they are not set in columns."""
	if len(lines) < _MIN_COLUMN_LINES * 2:
		return None
	gutter = statistics.median(bottom - top for _left, top, _right, bottom in map(_bounds, lines)) * 0.6
	columns = []
	for line in sorted(lines, key=lambda line: _bounds(line)[0]):
		left, _top, right, _bottom = _bounds(line)
		if columns and left - columns[-1][1] <= gutter:
			columns[-1][1] = max(columns[-1][1], right)
			columns[-1][2].append(line)
		else:
			columns.append([left, right, [line]])
	if len(columns) < 2:
		return None
	for left, right, members in columns:
		widths = [_bounds(line)[2] - _bounds(line)[0] for line in members]
		if len(members) < _MIN_COLUMN_LINES or statistics.median(widths) < textWidth * _MIN_COLUMN_SHARE:
			return None
	return [members for _left, _right, members in columns]


def _segments(lines):
	"""("flow", lines) and ("columns", [lines, ...]) parts from top to bottom; a wide line ends a column area."""
	if not lines:
		return []
	textWidth = max(_bounds(line)[2] for line in lines) - min(_bounds(line)[0] for line in lines)
	parts = []
	narrow = []

	def add(kind, content):
		if kind == "flow" and parts and parts[-1][0] == "flow":
			parts[-1][1].extend(content)
		else:
			parts.append((kind, content))

	def flush():
		if narrow:
			columns = _columnsOf(narrow, textWidth)
			add("columns" if columns else "flow", columns or list(narrow))
			narrow.clear()

	for line in sorted(lines, key=lambda line: _bounds(line)[1]):
		left, _top, right, _bottom = _bounds(line)
		if right - left > textWidth * _WIDE_LINE_SHARE:
			flush()
			add("flow", [line])
		else:
			narrow.append(line)
	flush()
	return parts


def _inside(line, table):
	left, top, right, bottom = _bounds(line)
	x, y = (left + right) / 2.0, (top + bottom) / 2.0
	return table["xs"][0] <= x <= table["xs"][-1] and table["ys"][0] <= y <= table["ys"][-1]


def buildBlocks(number, lines, tables, pageHeight, options):
	"""("flow", paragraphs), ("columns", [paragraphs, ...]) and ("table", table) in reading order."""
	order = {id(line): index for index, line in enumerate(lines)}

	whole = not tables and (options.singleColumn or [kind for kind, _content in _segments(lines)] == ["flow"])
	# Running text is judged on a whole page; a part of a page is too little to judge from.
	used = options if whole else dataclasses.replace(options, removeRunningText=False)

	def paragraphs(members):
		# The engine's own reading order is kept inside a block.
		return textFormat.buildPage(number, sorted(members, key=lambda line: order[id(line)]), pageHeight, used).paragraphs

	free = [line for line in lines if not any(_inside(line, table) for table in tables)]
	blocks = []
	rest = free
	for table in list(tables) + [None]:
		if table is None:
			above, rest = rest, []
		else:
			above = [line for line in rest if _bounds(line)[1] < table["ys"][0]]
			rest = [line for line in rest if _bounds(line)[1] >= table["ys"][0]]
		segments = [("flow", above)] if options.singleColumn else _segments(above)
		if above:
			for kind, content in segments:
				if kind == "flow":
					blocks.append(("flow", paragraphs(content)))
				else:
					blocks.append(("columns", [paragraphs(column) for column in content]))
		if table is not None:
			cells = [cell[:4] + [[textFormat.cleanLine(text) if options.cleanPunctuation else text for text in cell[4]]] for cell in table["cells"]]
			blocks.append(("table", {"xs": table["xs"], "ys": table["ys"], "cells": cells}))
	return blocks
