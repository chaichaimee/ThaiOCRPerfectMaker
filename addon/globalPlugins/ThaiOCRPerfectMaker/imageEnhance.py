# imageEnhance.py

# Page level clean-up for poor scans: removes a colour cast and uneven lighting (automatic white balance), stretches
# the contrast and sharpens soft pages. numpy and cv2 come from the downloaded libraries, so they are imported inside
# the functions that need them.

import logHandler

_ANALYSIS_SIDE = 640
_MAX_CAST = 14.0
_MAX_UNEVEN = 0.10
_MIN_PAPER_LEVEL = 205.0
_MIN_CONTRAST = 95.0
_MIN_SHARPNESS = 150.0
_BLANK_CONTRAST = 25.0


class PageQuality:
	def __init__(self, cast, unevenness, paperLevel, contrast, sharpness):
		self.cast = cast
		self.unevenness = unevenness
		self.paperLevel = paperLevel
		self.contrast = contrast
		self.sharpness = sharpness

	def isSoft(self):
		return self.sharpness < _MIN_SHARPNESS

	def needsEnhancement(self):
		if self.contrast < _BLANK_CONTRAST:
			return False
		return (
			self.cast > _MAX_CAST
			or self.unevenness > _MAX_UNEVEN
			or self.paperLevel < _MIN_PAPER_LEVEL
			or self.contrast < _MIN_CONTRAST
			or self.isSoft()
		)

	def describe(self):
		return "cast=%.1f uneven=%.3f paper=%.0f contrast=%.0f sharpness=%.0f" % (
			self.cast, self.unevenness, self.paperLevel, self.contrast, self.sharpness,
		)


def _smallCopy(image):
	import cv2

	height, width = image.shape[:2]
	factor = _ANALYSIS_SIDE / float(max(height, width))
	if factor >= 1.0:
		return image
	return cv2.resize(image, (max(1, int(width * factor)), max(1, int(height * factor))), interpolation=cv2.INTER_AREA)


def _backgroundMap(channel):
	"""Paper brightness per pixel: text strokes are removed with a maximum filter, then the result is smoothed."""
	import cv2

	background = cv2.dilate(channel, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
	background = cv2.medianBlur(background, 21)
	return cv2.GaussianBlur(background, (0, 0), 12)


def analyze(image):
	import cv2
	import numpy

	small = _smallCopy(image)
	gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
	channelLevels = [float(numpy.median(_backgroundMap(small[:, :, index]))) for index in range(3)]
	grayBackground = _backgroundMap(gray)
	paperLevel = float(numpy.median(grayBackground))
	low, high = numpy.percentile(grayBackground, (5, 95))
	unevenness = float(high - low) / max(paperLevel, 1.0)
	darkEnd, lightEnd = numpy.percentile(gray, (2, 98))
	# Sharpness is measured on a fixed width so it does not depend on the render resolution.
	fixed = cv2.resize(gray, (_ANALYSIS_SIDE, int(gray.shape[0] * _ANALYSIS_SIDE / max(gray.shape[1], 1)) or 1), interpolation=cv2.INTER_AREA)
	sharpness = float(cv2.Laplacian(fixed, cv2.CV_64F).var())
	return PageQuality(max(channelLevels) - min(channelLevels), unevenness, paperLevel, float(lightEnd - darkEnd), sharpness)


def enhance(image, quality=None):
	"""Returns a new BGR image with a white, even background and full contrast; the input is left unchanged."""
	import cv2
	import numpy

	quality = quality or analyze(image)
	height, width = image.shape[:2]
	small = _smallCopy(image)
	flattened = numpy.empty(image.shape, numpy.float32)
	for index in range(3):
		background = _backgroundMap(small[:, :, index]).astype(numpy.float32)
		background = cv2.resize(background, (width, height), interpolation=cv2.INTER_LINEAR)
		numpy.maximum(background, 1.0, out=background)
		flattened[:, :, index] = image[:, :, index].astype(numpy.float32) * (255.0 / background)
	numpy.clip(flattened, 0, 255, out=flattened)
	gray = cv2.cvtColor(flattened.astype(numpy.uint8), cv2.COLOR_BGR2GRAY)
	darkEnd = float(numpy.percentile(gray, 0.5))
	if darkEnd > 0 and darkEnd < 200:
		flattened = (flattened - darkEnd) * (255.0 / (255.0 - darkEnd))
		numpy.clip(flattened, 0, 255, out=flattened)
	result = flattened.astype(numpy.uint8)
	if quality.isSoft():
		softened = cv2.GaussianBlur(result, (0, 0), 1.6)
		result = cv2.addWeighted(result, 1.9, softened, -0.9, 0)
	return result


def prepare(image, mode):
	"""Applies the chosen mode (off, auto, always). Returns (image, enhanced)."""
	if mode == "off":
		return image, False
	try:
		quality = analyze(image)
		if mode == "auto" and not quality.needsEnhancement():
			return image, False
		logHandler.log.debug("ThaiOCRPerfectMaker: enhancing a page (%s)" % quality.describe())
		return enhance(image, quality), True
	except Exception:
		logHandler.log.debugWarning("ThaiOCRPerfectMaker: image enhancement failed, using the page as rendered", exc_info=True)
		return image, False
