# ocrWorker.py

import contextlib
import copy
import ctypes
import importlib
import os
import re
import statistics
import sys
import threading
import time
import types
from dataclasses import dataclass, field

import logHandler

from . import cerMonitor, corrections, dictionary, docxWriter, imageEnhance, libInstaller, libLoader, pageAnalysis, pageLayout, plainDocxWriter, readingMerge, resultFiles, resumeStore, spellCheck, spellFix, textFormat

PDF_EXTENSIONS = (".pdf",)
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".jpe", ".jfif", ".bmp", ".dib", ".tif", ".tiff", ".webp", ".jp2", ".pgm", ".ppm", ".pbm")
SUPPORTED_EXTENSIONS = PDF_EXTENSIONS + IMAGE_EXTENSIONS

# Longest side of a rendered PDF page in pixels; keeps a 400 DPI render of a poster-sized page from exhausting memory.
_MAX_RENDER_SIDE = 9000

STAGE_LOADING = "loading"
STAGE_READING = "reading"
STAGE_READ = "read"
STAGE_SAVING = "saving"
STAGE_DOWNLOADING = "downloading"
STAGE_PAUSED = "paused"

_CHECKPOINT_EVERY = 10

ERROR_MISSING_LIBS = "missingLibs"
ERROR_OPEN = "open"
ERROR_OCR = "ocr"
ERROR_WRITE = "write"
ERROR_OFFLINE = "offline"
ERROR_UNSUPPORTED = "unsupported"
ERROR_DOWNLOAD = "download"
ERROR_RESTART = "restart"
ERROR_RANGE = "range"


# A line read with less confidence than this is read again at other render sizes.
_DOUBT_BELOW = 0.9
_MIN_DOUBT_CHARS = 4
_ALTERNATE_SCALES = (1.25, 0.75)
_MAXIMUM_SCALES = (1.25, 0.75, 1.5, 0.6)
_MIN_OVERLAP = 0.5


@dataclass
class JobSettings:
	outputFormat: str = "txt"
	keepLayout: bool = False
	addPageNumbers: bool = True
	keepPageNumbers: bool = False
	keepLineBreaks: bool = True
	blankLines: bool = False
	cleanPunctuation: bool = True
	removeRunningText: bool = False
	singleColumn: bool = False
	convertFootnotes: bool = True
	fixVowels: bool = True
	useDictionary: bool = True
	enhanceImage: str = "auto"
	accuracy: str = "maximum"
	markIndents: bool = True
	indentStyle: str = "spaces"
	dpi: int = 200
	pageFrom: int = 0
	pageTo: int = 0
	pageNumbers: tuple = ()
	resultFolder: str = ""
	resultName: str = resultFiles.DEFAULT_NAME_TEMPLATE
	useRec2: bool = False
	threads: int = 1


@dataclass
class PageData:
	number: int
	lines: list
	height: int
	width: int = 0
	pointSize: tuple = None
	tables: list = field(default_factory=list)


@dataclass
class JobResult:
	status: str
	outputPath: str = ""
	pageCount: int = 0
	errorCode: str = ""
	detail: str = ""
	suspicious: int = 0


_engine = None
_engineKey = None
_engineLock = threading.Lock()


def releaseEngine():
	global _engine, _engineKey
	with _engineLock:
		_engine = None
		_engineKey = None


def _loadRuntimeModule():
	"""Import the downloaded OpenThai runtime as a package whose folder is ChaiChaimee\\bin\\<repo>\\runtime."""
	packageName = "ThaiOcrOpenThai"
	package = types.ModuleType(packageName)
	package.__path__ = [libLoader.modelPath("runtime")]
	sys.modules[packageName] = package
	for sub in ("thai_norm", "line_engine"):
		sys.modules.pop("%s.%s" % (packageName, sub), None)
	importlib.invalidate_caches()
	return importlib.import_module(packageName + ".line_engine")


def _getEngine(useRec2, threads):
	global _engine, _engineKey
	key = (bool(useRec2), int(threads))
	with _engineLock:
		if _engine is not None and _engineKey == key:
			return _engine
		_engine = None
		_engineKey = None
		libLoader.registerPaths()
		module = _loadRuntimeModule()
		cerMonitor.install(module)
		overrides = copy.deepcopy(libLoader.MODEL_TUNING)
		overrides["rec2"] = {"file": "rec2.onnx" if key[0] else ""}
		startedAt = time.perf_counter()
		previousCvThreads = None
		try:
			import cv2

			previousCvThreads = cv2.getNumThreads()
			_engine = module.LineOCR(libLoader.modelDir(), threads=key[1], **overrides)
		finally:
			if previousCvThreads is not None:
				cv2.setNumThreads(previousCvThreads)
		_engineKey = key
		logHandler.log.debug(
			"ThaiOCRPerfectMaker: engine ready in %.1fs (backend=%s, rec2=%s, threads=%d)"
			% (time.perf_counter() - startedAt, getattr(_engine, "backend", "?"), key[0], key[1])
		)
		return _engine


def _readLines(engine, image, useDictionary):
	"""The lines of one page image. With the dictionary on, a second choice of the recognizer that spells better is taken
	(cerMonitor); the second choices are dropped from the lines either way."""
	lines = engine.read(image)["lines"]
	apply = bool(useDictionary) and dictionary.isAvailable()
	lines, fixes = cerMonitor.refineLines(lines, apply)
	if fixes:
		logHandler.log.debug("ThaiOCRPerfectMaker: %d characters changed to the recognizer's second choice" % fixes)
	return lines


def _loadImagePages(path):
	import cv2
	import numpy

	with open(path, "rb") as imageFile:
		raw = numpy.frombuffer(imageFile.read(), numpy.uint8)
	if os.path.splitext(path)[1].lower() in (".tif", ".tiff"):
		found, frames = cv2.imdecodemulti(raw, cv2.IMREAD_COLOR)
		if found and frames:
			return list(frames)
	image = cv2.imdecode(raw, cv2.IMREAD_COLOR)
	if image is None:
		raise ValueError("unreadable image")
	return [image]


class PageSource:
	"""Opens a PDF or image file once and renders single pages on demand. Worker thread only."""

	def __init__(self, path, dpi):
		self._dpi = dpi
		self._document = None
		self._frames = []
		if os.path.splitext(path)[1].lower() in PDF_EXTENSIONS:
			import pypdfium2

			self._document = pypdfium2.PdfDocument(path)
			self.pageCount = len(self._document)
		else:
			self._frames = _loadImagePages(path)
			self.pageCount = len(self._frames)

	def pointSize(self, pageNumber):
		"""Paper size of a PDF page in points; None for an image file."""
		if self._document is None:
			return None
		page = self._document[pageNumber - 1]
		try:
			return tuple(page.get_size())
		finally:
			page.close()

	def render(self, pageNumber, scale=1.0):
		"""BGR pixels of a page (1-based); scale multiplies the base resolution."""
		if self._document is None:
			return self._scaledFrame(self._frames[pageNumber - 1], scale)
		import numpy

		page = self._document[pageNumber - 1]
		try:
			widthPoints, heightPoints = page.get_size()
			factor = min(self._dpi * scale / 72.0, _MAX_RENDER_SIDE / max(widthPoints, heightPoints, 1.0))
			bitmap = page.render(scale=factor)
			try:
				pixels = numpy.array(bitmap.to_numpy(), copy=True)
			finally:
				bitmap.close()
		finally:
			page.close()
		if pixels.ndim == 3 and pixels.shape[2] == 4:
			pixels = numpy.ascontiguousarray(pixels[:, :, :3])
		return pixels

	@staticmethod
	def _scaledFrame(frame, scale):
		if scale == 1.0:
			return frame
		import cv2

		height, width = frame.shape[:2]
		return cv2.resize(frame, (max(1, int(width * scale)), max(1, int(height * scale))), interpolation=cv2.INTER_CUBIC)

	def close(self):
		document, self._document = self._document, None
		if document is not None:
			document.close()
		self._frames = []


def _selectPages(total, settings):
	"""Page numbers to convert, ascending; ValueError when none of the requested pages exists in the document."""
	if settings.pageNumbers:
		selected = sorted({number for number in settings.pageNumbers if 1 <= number <= total})
	else:
		first = settings.pageFrom or 1
		last = min(settings.pageTo or total, total)
		selected = list(range(first, last + 1)) if first <= last else []
	if not selected:
		raise ValueError("page selection outside the document")
	return selected


def _bareLength(text):
	return len(text.replace(" ", ""))


def _bounds(box, scale):
	xs = [point[0] / scale for point in box]
	ys = [point[1] / scale for point in box]
	return min(xs), min(ys), max(xs), max(ys)


def _overlapShare(first, second):
	left, top = max(first[0], second[0]), max(first[1], second[1])
	right, bottom = min(first[2], second[2]), min(first[3], second[3])
	if right <= left or bottom <= top:
		return 0.0
	common = (right - left) * (bottom - top)
	union = (first[2] - first[0]) * (first[3] - first[1]) + (second[2] - second[0]) * (second[3] - second[1]) - common
	# Intersection over union: a tiny stray fragment inside a long line must not borrow that line's text.
	return common / union if union > 0 else 0.0


# A vowel mark directly after another vowel mark, or a tone mark after a tone mark, cannot occur in Thai spelling.
_STACKED_MARKS = re.compile("[\u0e31\u0e34-\u0e3a][\u0e31\u0e34-\u0e3a\u0e47]|[\u0e48-\u0e4b][\u0e48-\u0e4b]")
_MARKS_ONLY = re.compile("[\u0e31\u0e34-\u0e3a\u0e47-\u0e4e]")
_MIN_NORM_LINES = 5
_MIN_NORM_CHARS = 12
_DENSITY_SHARE = 0.9
_TALL_SHARE = 1.3


def _hasStackedMarks(text):
	return _STACKED_MARKS.search(text) is not None


def _extent(line):
	xs = [point[0] for point in line["box"]]
	ys = [point[1] for point in line["box"]]
	width = max(xs) - min(xs)
	height = max(ys) - min(ys)
	letters = len(_MARKS_ONLY.sub("", line["text"]).replace(" ", ""))
	return width, height, letters


def _pageNorms(lines):
	"""Typical letters per pixel and line height of the page, or None when there are too few long lines."""
	longLines = [_extent(line) for line in lines if _bareLength(line["text"]) >= _MIN_NORM_CHARS]
	longLines = [extent for extent in longLines if extent[0] > 0]
	if len(longLines) < _MIN_NORM_LINES:
		return None
	return statistics.median(letters / width for width, _height, letters in longLines), statistics.median(height for _width, height, _letters in longLines)


def _suspectLines(lines, useDictionary=False):
	"""Lines worth reading again: low confidence, impossible mark order, too few letters for the width (characters
	were dropped) or a box much taller than the other lines (the crop was wrong). Confidence alone is not enough,
	because a line that lost characters can still be read with high confidence."""
	norms = _pageNorms(lines)
	suspects = []
	for line in lines:
		if _bareLength(line["text"]) < _MIN_DOUBT_CHARS:
			continue
		if line["confidence"] < _DOUBT_BELOW or _hasStackedMarks(line["text"]):
			suspects.append(line)
			continue
		if useDictionary and dictionary.unknownCount(line["text"]) >= _UNKNOWN_LETTERS_SUSPECT:
			suspects.append(line)
			continue
		if norms is None:
			continue
		width, height, letters = _extent(line)
		if width > 0 and _bareLength(line["text"]) >= _MIN_NORM_CHARS and letters / width < norms[0] * _DENSITY_SHARE:
			suspects.append(line)
		elif height > norms[1] * _TALL_SHARE:
			suspects.append(line)
	return suspects


_MIN_DOMINANT_CONFIDENCE = 0.85
_MIN_LENGTH_SHARE = 0.85
# A reading is dropped when it has at least this many more dictionary-unknown letters than the best reading.
_DICTIONARY_MARGIN = 2
# A line with at least this many letters the dictionary cannot explain is worth reading again.
_UNKNOWN_LETTERS_SUSPECT = 3


def _isSubsequence(small, large):
	remaining = iter(large)
	return all(char in remaining for char in small)


def _chooseReading(line, counterparts, useDictionary=False):
	"""Picks the best of several readings of one line. A reading that is much shorter than the others lost most of the
	line and is dropped. With a dictionary, a reading with clearly more letters outside the known words than the best
	one is dropped too (a difference of one letter is not enough: names are never in a dictionary). This recognizer
	mostly loses characters rather than inventing them, so of the readings that are left, one that contains another
	as a subsequence is the better one; after that the reading most of the others agree with, then the most confident
	one. The line itself wins every tie."""
	candidates = [line] + counterparts
	pool = [candidate for candidate in candidates if not _hasStackedMarks(candidate["text"])] or candidates
	longest = max(_bareLength(candidate["text"]) for candidate in pool)
	pool = [candidate for candidate in pool if _bareLength(candidate["text"]) >= longest * _MIN_LENGTH_SHARE]
	if useDictionary and len(pool) > 1:
		unknown = [dictionary.unknownCount(candidate["text"]) for candidate in pool]
		limit = min(unknown) + _DICTIONARY_MARGIN
		pool = [candidate for candidate, count in zip(pool, unknown) if count <= limit]
	bare = [candidate["text"].replace(" ", "") for candidate in pool]
	unknowns = [dictionary.unknownCount(candidate["text"]) if useDictionary else 0 for candidate in pool]

	def rank(index):
		text = bare[index]
		# A longer reading that contains a shorter one wins, unless the dictionary finds more unknown letters in it.
		dominated = sum(
			1
			for other, otherUnknown in zip(bare, unknowns)
			if other != text and len(other) < len(text) and unknowns[index] <= otherUnknown and _isSubsequence(other, text)
		)
		trusted = pool[index]["confidence"] >= _MIN_DOMINANT_CONFIDENCE
		support = sum(1 for other in bare if other == text)
		return (dominated if trusted else 0, support, -unknowns[index], pool[index]["confidence"])

	best = max(range(len(pool)), key=rank)
	# Readings of the same letters can differ in spaces; the recognizer drops spaces far more often than it adds them.
	sameLetters = [candidate for candidate, text in zip(pool, bare) if text == bare[best]]
	return max(sameLetters, key=lambda candidate: (candidate["text"].count(" "), candidate["confidence"]))


def _compareReadings(engine, source, pageNumber, baseImage, lines, enhanced, everyLine, useDictionary=False, scales=_ALTERNATE_SCALES):
	"""Lines the recognizer is unsure about are often right at another render size, so only those are replaced."""
	doubtful = list(lines) if everyLine else _suspectLines(lines, useDictionary)
	if not doubtful:
		return lines
	alternates = []
	for scale in scales:
		image = source.render(pageNumber, scale)
		if enhanced:
			image = imageEnhance.prepare(image, "always")[0]
		ratio = image.shape[1] / float(baseImage.shape[1])
		reading = _readLines(engine, image, useDictionary)
		alternates.append([(_bounds(other["box"], ratio), other) for other in reading])
	replacements = {}
	evidence = {}
	merging = useDictionary and dictionary.isAvailable()
	for line in doubtful:
		baseBounds = _bounds(line["box"], 1.0)
		counterparts = []
		for pool in alternates:
			best, bestShare = None, _MIN_OVERLAP
			for bounds, other in pool:
				share = _overlapShare(baseBounds, bounds)
				if share >= bestShare:
					best, bestShare = other, share
			if best is not None:
				counterparts.append(best)
		chosen = _chooseReading(line, counterparts, useDictionary)
		readings = [other["text"] for other in counterparts] + [line["text"]]
		evidence[id(line)] = readings
		text = chosen["text"]
		if merging:
			text = readingMerge.mergeMarks(text, readings, dictionary.segmentScore)
		if chosen is not line or text != chosen["text"]:
			replacements[id(line)] = dict(chosen, text=text)
	improved = []
	for line in lines:
		chosen = replacements.get(id(line))
		kept = dict(line)
		if chosen is not None:
			kept["text"] = chosen["text"]
			kept["confidence"] = chosen["confidence"]
		if id(line) in evidence:
			kept["readings"] = evidence[id(line)]
		improved.append(kept)
	logHandler.log.debug("ThaiOCRPerfectMaker: page %d: %d doubtful lines re-read, %d improved" % (pageNumber, len(doubtful), len(replacements)))
	return improved


_THREAD_MODE_BACKGROUND_BEGIN = 0x00010000
_THREAD_PRIORITY_BELOW_NORMAL = -1


def _lowerThreadPriority():
	"""Puts the calling thread in Windows background mode: lowest CPU share, and low disk and memory priority too.

	Falls back to a slightly lower CPU priority when background mode is refused.
	"""
	windll = getattr(ctypes, "windll", None)
	if windll is None:
		return
	try:
		thread = windll.kernel32.GetCurrentThread()
		if windll.kernel32.SetThreadPriority(thread, _THREAD_MODE_BACKGROUND_BEGIN):
			return
		windll.kernel32.SetThreadPriority(thread, _THREAD_PRIORITY_BELOW_NORMAL)
	except (OSError, AttributeError):
		logHandler.log.debugWarning("ThaiOCRPerfectMaker: could not lower worker thread priority", exc_info=True)


@contextlib.contextmanager
def _limitedImageThreads(count):
	"""Keeps OpenCV to the configured number of threads while a job runs, then gives the previous setting back.

	OpenCV starts its own worker threads at normal priority, which the lowered priority of the OCR thread does not
	reach, so without this limit every resize and filter of a page can use all cores and slow NVDA down.
	"""
	try:
		import cv2
	except ImportError:
		yield
		return
	previous = None
	try:
		previous = cv2.getNumThreads()
		cv2.setNumThreads(int(count))
	except (AttributeError, cv2.error):
		logHandler.log.debugWarning("ThaiOCRPerfectMaker: could not limit the OpenCV threads", exc_info=True)
	try:
		yield
	finally:
		if previous is not None:
			cv2.setNumThreads(previous)


class OcrJob(threading.Thread):
	"""Runs one file through render, OCR and save. Callbacks arrive on this worker thread, never on the main thread."""

	def __init__(self, path, settings, onProgress, onDone, resumeState=None):
		super().__init__(name="ThaiOCRPerfectMaker-worker", daemon=True)
		self.path = path
		self.settings = settings
		self._onProgress = onProgress
		self._onDone = onDone
		self._resumeState = resumeState
		self._cancelEvent = threading.Event()
		self._runEvent = threading.Event()
		self._runEvent.set()
		self.pagesRead = 0

	def cancel(self):
		self._cancelEvent.set()
		self._runEvent.set()

	def pause(self):
		self._runEvent.clear()

	def resume(self):
		self._runEvent.set()

	def isPaused(self):
		return not self._runEvent.is_set()

	def _checkpoint(self, pages, selected):
		"""Writes the finished pages to disk so the conversion can be continued after Stop, a crash or another day."""
		if not pages:
			return
		try:
			resumeStore.save(self.path, self.settings, selected, [(page.number, page.height, page.lines, page.width, page.pointSize, page.tables) for page in pages])
		except (OSError, ValueError, TypeError):
			logHandler.log.warning("ThaiOCRPerfectMaker: could not save the progress", exc_info=True)

	def isCancelled(self):
		return self._cancelEvent.is_set()

	def run(self):
		_lowerThreadPriority()
		try:
			result = self._process()
		except Exception:
			logHandler.log.error("ThaiOCRPerfectMaker: unexpected failure", exc_info=True)
			result = JobResult("error", errorCode=ERROR_OCR, detail="unexpected failure")
		self._onDone(self, result)

	def _downloadLibraries(self):
		lastShown = [-1]

		def report(index, total, name, fraction):
			percent = int(fraction * 100)
			if percent != lastShown[0] or fraction == 0.0:
				lastShown[0] = percent
				self._onProgress(self, index, total, STAGE_DOWNLOADING, (name, fraction))

		try:
			libInstaller.installMissing(self._cancelEvent, report)
		except libInstaller.SetupError as error:
			if error.code == libInstaller.CANCELLED:
				return JobResult("cancelled")
			logHandler.log.error("ThaiOCRPerfectMaker: library download failed (%s): %s" % (error.code, error.detail), exc_info=True)
			code = {
				libInstaller.OFFLINE: ERROR_OFFLINE,
				libInstaller.UNSUPPORTED: ERROR_UNSUPPORTED,
				libInstaller.RESTART: ERROR_RESTART,
			}.get(error.code, ERROR_DOWNLOAD)
			return JobResult("error", errorCode=code, detail=error.detail)
		stillMissing = libLoader.missingModels() or libLoader.missingModules() or libLoader.brokenModules()
		if stillMissing:
			return JobResult("error", errorCode=ERROR_MISSING_LIBS, detail=", ".join(stillMissing))
		return None

	def _process(self):
		unusable = libLoader.missingModels() or libLoader.missingModules() or libLoader.brokenModules()
		logHandler.log.info("ThaiOCRPerfectMaker: job started for %s (components missing: %s)" % (os.path.basename(self.path), unusable))
		if unusable:
			failure = self._downloadLibraries()
			if failure is not None:
				return failure
		self._onProgress(self, 0, 0, STAGE_LOADING)
		try:
			engine = _getEngine(self.settings.useRec2, min(self.settings.threads, os.cpu_count() or 1))
		except (ImportError, OSError, RuntimeError, ValueError):
			logHandler.log.error("ThaiOCRPerfectMaker: could not start the OCR engine", exc_info=True)
			return JobResult("error", errorCode=ERROR_MISSING_LIBS, detail="OCR engine failed to load")
		if self.isCancelled():
			return JobResult("cancelled")

		with _limitedImageThreads(min(self.settings.threads, os.cpu_count() or 1)):
			try:
				source = PageSource(self.path, self.settings.dpi)
			except Exception:
				logHandler.log.error("ThaiOCRPerfectMaker: could not open %s" % os.path.basename(self.path), exc_info=True)
				return JobResult("error", errorCode=ERROR_OPEN, detail=os.path.basename(self.path))
			try:
				return self._convert(engine, source)
			finally:
				source.close()

	def _convert(self, engine, source):
		try:
			selected = _selectPages(source.pageCount, self.settings)
		except ValueError:
			logHandler.log.warning("ThaiOCRPerfectMaker: the chosen pages do not fit a document of %d pages" % source.pageCount)
			return JobResult("error", errorCode=ERROR_RANGE, detail=str(source.pageCount))
		count = len(selected)
		pages = []
		if self._resumeState is not None:
			pages = [PageData(entry["number"], entry["lines"], entry["height"], entry.get("width", 0), entry.get("pointSize"), entry.get("tables", [])) for entry in self._resumeState["pages"] if entry["number"] in selected]
		finished = set(page.number for page in pages)
		self.pagesRead = len(pages)
		unsaved = 0
		doubtfulLeft = 0
		for position, number in enumerate(selected, 1):
			if number not in finished and not self._runEvent.is_set():
				self._onProgress(self, position, count, STAGE_PAUSED, number)
				self._checkpoint(pages, selected)
				self._runEvent.wait()
			if self.isCancelled():
				self._checkpoint(pages, selected)
				return JobResult("cancelled")
			if number in finished:
				self._onProgress(self, position, count, STAGE_READ, number)
				continue
			self._onProgress(self, position, count, STAGE_READING, number)
			startedAt = time.perf_counter()
			try:
				pixels = source.render(number)
				pixels, enhanced = imageEnhance.prepare(pixels, self.settings.enhanceImage)
				lines = _readLines(engine, pixels, self.settings.useDictionary)
				if self.settings.accuracy != "fast":
					lines = _compareReadings(
						engine, source, number, pixels, lines, enhanced, self.settings.accuracy in ("best", "maximum"), self.settings.useDictionary,
						_MAXIMUM_SCALES if self.settings.accuracy == "maximum" else _ALTERNATE_SCALES,
					)
				pageHeight, pageWidth = pixels.shape[:2]
				pointSize = source.pointSize(number)
				tables = pageAnalysis.analyze(engine, pixels, lines) if self.settings.outputFormat == "docx" and self.settings.keepLayout else []
			except Exception:
				logHandler.log.error("ThaiOCRPerfectMaker: could not read page %d" % number, exc_info=True)
				return JobResult("error", errorCode=ERROR_OCR, detail="page %d" % number)
			finally:
				pixels = None
			doubtfulLeft += len(_suspectLines(lines, self.settings.useDictionary))
			logHandler.log.debug("ThaiOCRPerfectMaker: page %d/%d read in %.1fs" % (position, count, time.perf_counter() - startedAt))
			pages.append(PageData(number, lines, pageHeight, pageWidth, pointSize, tables))
			self.pagesRead = len(pages)
			unsaved += 1
			if unsaved >= _CHECKPOINT_EVERY:
				unsaved = 0
				self._checkpoint(pages, selected)
			self._onProgress(self, position, count, STAGE_READ, number)
		touched = sum(1 for page in pages for line in page.lines if line.get("cerFixes"))
		logHandler.log.info("ThaiOCRPerfectMaker: %d lines changed to the recognizer's second choice" % touched)
		if self.settings.accuracy in ("best", "maximum"):
			entries = [(line["text"], line.get("readings", [])) for page in pages for line in page.lines]
			texts, settled = readingMerge.settleFromDocument(entries)
			cursor = 0
			for page in pages:
				for position, line in enumerate(page.lines):
					final = dict(line, text=texts[cursor])
					final.pop("readings", None)
					page.lines[position] = final
					cursor += 1
			logHandler.log.info("ThaiOCRPerfectMaker: %d spellings settled from the rest of the document" % settled)
		if self.settings.fixVowels:
			fixed = spellFix.voteVowels([page.lines for page in pages])
			logHandler.log.info("ThaiOCRPerfectMaker: %d vowel readings corrected from the rest of the document" % fixed)
		if self.settings.useDictionary and dictionary.isAvailable():
			repaired = 0
			for page in pages:
				for position, line in enumerate(page.lines):
					text = dictionary.repairVowels(line["text"])
					if text != line["text"]:
						page.lines[position] = dict(line, text=text)
						repaired += 1
			logHandler.log.info("ThaiOCRPerfectMaker: %d lines had a vowel corrected from the dictionary" % repaired)
		suspicious = 0
		if self.settings.useDictionary and dictionary.isAvailable():
			corrected = corrections.applyToPages(pages)
			corrected += spellCheck.autoCorrectPages(pages)
			suspicious = corrections.suspiciousCount([line["text"] for page in pages for line in page.lines])
			logHandler.log.info("ThaiOCRPerfectMaker: %d lines corrected from known mistakes, %d suspicious words remain" % (corrected, suspicious))
		if self.isCancelled():
			self._checkpoint(pages, selected)
			return JobResult("cancelled")
		if not pages:
			return JobResult("error", errorCode=ERROR_OPEN, detail="no pages")
		logHandler.log.info("ThaiOCRPerfectMaker: %d pages read, %d lines remain doubtful" % (len(pages), doubtfulLeft))
		self._onProgress(self, count, count, STAGE_SAVING)
		try:
			savedPath = self._save(pages)
		except OSError:
			logHandler.log.error("ThaiOCRPerfectMaker: could not write the result file", exc_info=True)
			return JobResult("error", errorCode=ERROR_WRITE)
		resumeStore.clear(self.path)
		if self.settings.useDictionary and dictionary.isAvailable():
			# The spelling error window lists words by a wider rule than a count of unknown stretches; ask it, so the number spoken matches its list.
			listed = spellCheck.countIssues(savedPath)
			if listed is not None:
				suspicious = listed
		return JobResult("done", outputPath=savedPath, pageCount=len(pages), suspicious=suspicious)

	@staticmethod
	def _traceRunningText(message):
		# Numbers only, never page text; the first pages of a job are enough to see why a header stayed.
		match = re.match(r"page (\d+) ", message)
		if match and int(match.group(1)) <= 8:
			logHandler.log.info("ThaiOCRPerfectMaker: running text, " + message)

	def _save(self, pages):
		settings = self.settings
		keepLayout = settings.outputFormat == "docx" and settings.keepLayout
		options = textFormat.LayoutOptions(
			# A Word file that keeps the original layout always follows the printed lines.
			keepLineBreaks=settings.keepLineBreaks or keepLayout,
			blankLines=settings.blankLines,
			cleanPunctuation=settings.cleanPunctuation,
			removeRunningText=settings.removeRunningText,
			singleColumn=settings.singleColumn,
			convertFootnotes=settings.convertFootnotes,
			addPageNumbers=settings.addPageNumbers,
			markIndents=settings.markIndents,
			indentText="\t" if settings.indentStyle == "tab" else textFormat.INDENT_MARK,
		)
		running = textFormat.repeatedRunningLines(pages) if settings.removeRunningText else set()
		if settings.removeRunningText:
			options.runningProfile = textFormat.buildRunningProfile(pages, options, running)
		if settings.removeRunningText:
			textFormat.trace = self._traceRunningText
		try:
			contents = [
				textFormat.buildPage(page.number, [line for line in page.lines if id(line) not in running], page.height, options)
				for page in pages
			]
		finally:
			textFormat.trace = None
		for page, content in zip(pages, contents):
			content.width, content.height, content.pointSize = page.width, page.height, page.pointSize
			if keepLayout:
				content.raw = [line for line in page.lines if id(line) not in running]
				content.blocks = pageLayout.buildBlocks(page.number, content.raw, page.tables, page.height, options)
		if not settings.keepPageNumbers:
			# The page label counts the pages of the result; the original number was only needed to read the page.
			for label, content in enumerate(contents, 1):
				content.number = label
		if settings.outputFormat == "docx":
			writer = docxWriter if keepLayout else plainDocxWriter
			extension, document = ".docx", writer.buildDocx(contents, options)
		else:
			extension, document = ".txt", textFormat.renderText(contents, options)
		wantedPath = resultFiles.chooseOutputPath(self.path, settings.resultFolder, settings.resultName, extension)
		return resultFiles.writeResult(wantedPath, document)
