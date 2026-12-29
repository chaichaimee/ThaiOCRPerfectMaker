# thaiOcrCore.py

import os
import threading

import addonHandler
import api
import core
import globalPluginHandler
import globalVars
import gui
import logHandler
import scriptHandler
import tones
import ui
import winUser
import wx

from . import (
	explorerSelection,
	libInstaller,
	libLoader,
	ocrWorker,
	pdfCutter,
	progressDialog,
	resumeStore,
	settingsPanel,
	settingsStore,
	spellCheck,
	spellDialog,
)

addonHandler.initTranslation()

_IMAGE_PATTERNS = ";".join("*" + extension for extension in ocrWorker.IMAGE_EXTENSIONS)
_FILE_WILDCARD = (
	"PDF and images|*.pdf;" + _IMAGE_PATTERNS
	+ "|PDF (*.pdf)|*.pdf"
	+ "|Images|" + _IMAGE_PATTERNS
)
# Time allowed between two presses of the command for them to count as a double press.
_DOUBLE_PRESS_MS = 450


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	# Translators: Category of ThaiOCRPerfectMaker commands in the Input Gestures dialog.
	scriptCategory = _("ThaiOCRPerfect Maker")

	def __init__(self):
		super().__init__()
		self._job = None
		self._dialog = None
		self._returnWindow = 0
		self._busyResolving = False
		self._spellBusy = False
		self._pressTimer = None
		self._setupCancel = threading.Event()
		self._secure = globalVars.appArgs.secure
		if self._secure:
			return
		logHandler.log.info("ThaiOCRPerfectMaker: loaded, data folder %s" % libLoader.librariesDir())
		settingsPanel.registerPanel()
		self.bindGesture("kb:alt+windows+o", "startOcr")
		threading.Thread(target=self._backgroundSetup, name="ThaiOCRPerfectMaker-setup", daemon=True).start()

	def terminate(self):
		self._cancelPressTimer()
		self._setupCancel.set()
		if self._job is not None:
			self._job.cancel()
		self._closeDialog()
		settingsPanel.unregisterPanel()
		ocrWorker.releaseEngine()
		libLoader.release()
		super().terminate()

	def _backgroundSetup(self):
		"""Fetches the OCR model and packages when bin is empty or outdated; silent unless something was downloaded."""
		try:
			os.makedirs(libLoader.librariesDir(), exist_ok=True)
			libLoader.cleanStale()
			if not libInstaller.setupNeeded():
				return
			# Nothing was ever installed: the whole download is ahead and takes minutes, so a beep says it has begun.
			firstInstall = libInstaller.isFirstInstall()
			if firstInstall:
				wx.CallAfter(self._beepDownloadStarted)
			libInstaller.installMissing(self._setupCancel, lambda *state: None)
		except libInstaller.SetupError as error:
			if error.code == libInstaller.RESTART:
				wx.CallAfter(self._announceRestart)
			elif error.code != libInstaller.CANCELLED:
				logHandler.log.warning("ThaiOCRPerfectMaker: background download failed (%s): %s" % (error.code, error.detail))
			return
		except Exception:
			logHandler.log.error("ThaiOCRPerfectMaker: background setup failed", exc_info=True)
			return
		wx.CallAfter(self._announceReady, firstInstall)

	def _beepDownloadStarted(self):
		if not self._setupCancel.is_set():
			tones.beep(440, 150)

	def _announceRestart(self):
		if not self._setupCancel.is_set():
			ui.message(self._errorText(ocrWorker.ERROR_RESTART))

	def _announceReady(self, firstInstall=False):
		if not self._setupCancel.is_set():
			if firstInstall:
				# The second beep marks the end of the first download; the message follows it.
				tones.beep(880, 150)
			# Translators: Spoken when ThaiOCRPerfectMaker finished downloading its components in the background.
			ui.message(_("ThaiOCRPerfect Maker components are ready."))

	@scriptHandler.script(
		# Translators: Description of the command that starts Thai OCR in the Input Gestures dialog. Pressing it twice opens the settings.
		description=_("Converts the selected PDF or image file to a text or Word file with Thai OCR, or checks the spelling of the selected text or Word file; press twice to open the ThaiOCRPerfect Maker settings; press three times to cut the selected PDF file with PDF Cutter")
	)
	def script_startOcr(self, gesture):
		if self._secure:
			return
		count = scriptHandler.getLastScriptRepeatCount()
		self._cancelPressTimer()
		if count == 0:
			# The window to work on is the one in front now; the action starts only when no second press follows.
			foreground = winUser.getForegroundWindow()
			self._pressTimer = wx.CallLater(_DOUBLE_PRESS_MS, self._onSinglePress, foreground)
		elif count == 1:
			# Settings open only when no third press follows.
			self._pressTimer = wx.CallLater(_DOUBLE_PRESS_MS, self._onDoublePress)
		else:
			wx.CallAfter(self._startCut, winUser.getForegroundWindow())

	def _onDoublePress(self):
		self._pressTimer = None
		logHandler.log.info("ThaiOCRPerfectMaker: double press, opening the settings")
		self._openSettings()

	def _cancelPressTimer(self):
		timer, self._pressTimer = self._pressTimer, None
		if timer is not None and timer.IsRunning():
			timer.Stop()

	def _openSettings(self):
		gui.mainFrame.popupSettingsDialog(gui.settingsDialogs.NVDASettingsDialog, settingsPanel.ThaiOcrSettingsPanel)

	def _onSinglePress(self, foregroundWindow):
		self._pressTimer = None
		self._startConversion(foregroundWindow)

	def _startConversion(self, foregroundWindow):
		logHandler.log.info("ThaiOCRPerfectMaker: start command pressed")
		if self._job is not None:
			if self._job.isCancelled():
				# Translators: Spoken when the user starts OCR while a cancelled conversion is still finishing its current page.
				ui.message(_("The previous conversion is still stopping. Please wait a moment."))
			else:
				# Translators: Spoken when the user starts OCR while another conversion is running.
				ui.message(_("ThaiOCRPerfect Maker is already converting a file."))
				if self._dialog is not None:
					self._dialog.Raise()
			return
		if self._busyResolving:
			return
		self._returnWindow = foregroundWindow
		explorerWindow = self._explorerWindowHandle()
		if not explorerWindow:
			wx.CallAfter(self._chooseFile, "")
			return
		self._busyResolving = True
		threading.Thread(target=self._resolveExplorerSelection, args=(explorerWindow,), name="ThaiOCRPerfectMaker-selection", daemon=True).start()

	def _explorerWindowHandle(self):
		foreground = api.getForegroundObject()
		if not foreground or getattr(foreground.appModule, "appName", "") != "explorer":
			return 0
		return foreground.windowHandle

	def _resolveExplorerSelection(self, explorerWindow, callback=None):
		selectedPath = ""
		try:
			selectedPath = explorerSelection.getSelectedFile(explorerWindow)
		except Exception:
			logHandler.log.debugWarning("ThaiOCRPerfectMaker: could not read the Explorer selection", exc_info=True)
		wx.CallAfter(callback or self._onSelectionResolved, selectedPath)

	def _onSelectionResolved(self, selectedPath):
		self._busyResolving = False
		logHandler.log.info("ThaiOCRPerfectMaker: Explorer selection resolved to %r" % os.path.basename(selectedPath))
		extension = os.path.splitext(selectedPath)[1].lower()
		if os.path.isfile(selectedPath) and extension in spellCheck.SUPPORTED_EXTENSIONS:
			self._beginSpell(selectedPath)
			return
		if os.path.isfile(selectedPath) and extension in ocrWorker.SUPPORTED_EXTENSIONS:
			self._beginJob(selectedPath)
			return
		if os.path.isdir(selectedPath):
			self._chooseFile(selectedPath)
		else:
			self._chooseFile(os.path.dirname(selectedPath) if selectedPath else "")

	def _beginSpell(self, path):
		if self._spellBusy:
			return
		self._spellBusy = True
		tones.beep(800, 100)
		threading.Thread(target=self._spellWorker, args=(path,), name="ThaiOCRPerfectMaker-spell", daemon=True).start()

	def _spellWorker(self, path):
		try:
			document = spellCheck.Document(path)
			issues = spellCheck.findIssues(document)
		except Exception:
			logHandler.log.error("ThaiOCRPerfectMaker: could not check the spelling of %r" % path, exc_info=True)
			wx.CallAfter(self._spellFinished, None, [])
			return
		wx.CallAfter(self._spellFinished, document, issues)

	def _spellFinished(self, document, issues):
		self._spellBusy = False
		if document is None:
			# Translators: Spoken when the file chosen for the spelling check could not be read.
			ui.message(_("The file could not be checked."))
			return
		if not issues:
			# Translators: Spoken when the spelling check found nothing suspicious.
			ui.message(_("No spelling errors found"))
			return
		# Translators: Spoken when the spelling error window opens; {count} is the number of suspicious words found.
		wx.CallLater(700, ui.message, _("{count} suspicious words found").format(count=len(issues)))
		gui.mainFrame.prePopup()
		dialog = spellDialog.SpellDialog(gui.mainFrame, document, issues)
		try:
			dialog.showAndFocus()
		finally:
			dialog.Destroy()
			gui.mainFrame.postPopup()

	def _startCut(self, foregroundWindow):
		if self._busyResolving:
			return
		explorerWindow = self._explorerWindowHandle()
		if not explorerWindow:
			ui.message(self._selectPdfText())
			return
		self._busyResolving = True
		threading.Thread(
			target=self._resolveExplorerSelection, args=(explorerWindow, self._onCutSelectionResolved), name="ThaiOCRPerfectMaker-selection", daemon=True
		).start()

	def _selectPdfText(self):
		# Translators: Spoken when the PDF Cutter command is used without a PDF file selected in File Explorer.
		return _("Select a PDF file in File Explorer first.")

	def _onCutSelectionResolved(self, selectedPath):
		self._busyResolving = False
		if not (os.path.isfile(selectedPath) and selectedPath.lower().endswith(".pdf")):
			ui.message(self._selectPdfText())
			return
		tones.beep(800, 100)
		threading.Thread(target=self._cutWorker, args=(selectedPath, settingsStore.load()), name="ThaiOCRPerfectMaker-cut", daemon=True).start()

	def _cutWorker(self, path, conf):
		try:
			libLoader.registerPaths()
			if not libLoader.moduleAvailable("pypdfium2"):
				wx.CallAfter(self._announceCut, self._errorText(ocrWorker.ERROR_MISSING_LIBS), False)
				return
			total = pdfCutter.pageCount(path)
			pageList = settingsStore.parsePageList(conf["cutList"]) if conf["cutMode"] == "list" else None
			first = settingsStore.pageNumber(conf["cutFrom"]) or 0
			last = settingsStore.pageNumber(conf["cutTo"]) or 0
			chosen = pdfCutter.chosenPages(total, conf["cutMode"], first, last, pageList)
			kept = pdfCutter.keptPages(total, chosen, conf["cutResult"] == "keep")
			target = pdfCutter.outputPath(path)
			pdfCutter.cut(path, target, kept)
		except pdfCutter.CutError as error:
			wx.CallAfter(self._announceCut, self._cutErrorText(error.code), False)
			return
		except Exception:
			logHandler.log.error("ThaiOCRPerfectMaker: PDF Cutter failed", exc_info=True)
			wx.CallAfter(self._announceCut, self._cutErrorText(pdfCutter.WRITE), False)
			return
		# Translators: Spoken when PDF Cutter finished. {name} is the new file, {count} the number of pages in it.
		wx.CallAfter(self._announceCut, _("Created {name} with {count} pages").format(name=os.path.basename(target), count=len(kept)), True)

	def _cutErrorText(self, code):
		if code == pdfCutter.EMPTY:
			# Translators: Spoken when PDF Cutter has no page to work with.
			return _("No page was selected. Set the pages in the PDF Cutter settings.")
		if code == pdfCutter.RANGE:
			# Translators: Spoken when the pages in the PDF Cutter settings do not exist in the PDF file.
			return _("The pages in the PDF Cutter settings do not exist in this file.")
		if code == pdfCutter.OPEN:
			# Translators: Spoken when PDF Cutter could not open the file.
			return _("The PDF file could not be opened.")
		# Translators: Spoken when PDF Cutter could not write the new file.
		return _("The new PDF file could not be written.")

	def _announceCut(self, message, success):
		if success:
			tones.beep(1000, 100)
		ui.message(message)

	def _chooseFile(self, startFolder):
		if not startFolder or not os.path.isdir(startFolder):
			lastFolder = settingsStore.load()["lastFolder"]
			startFolder = lastFolder if os.path.isdir(lastFolder) else ""
		gui.mainFrame.prePopup()
		dialog = wx.FileDialog(
			gui.mainFrame,
			# Translators: Title of the dialog used to choose a file for Thai OCR.
			_("Choose a PDF or image file"),
			defaultDir=startFolder,
			wildcard=_FILE_WILDCARD,
			style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
		)
		try:
			accepted = dialog.ShowModal() == wx.ID_OK
			chosenPath = dialog.GetPath()
		finally:
			dialog.Destroy()
			gui.mainFrame.postPopup()
		if not accepted:
			return
		self._beginJob(chosenPath)

	def _readJobSettings(self):
		conf = settingsStore.load()
		pageFrom = pageTo = 0
		pageNumbers = ()
		if conf["pageMode"] == "range":
			pageFrom = settingsStore.pageNumber(conf["pageFrom"]) or 0
			pageTo = settingsStore.pageNumber(conf["pageTo"]) or 0
		elif conf["pageMode"] == "list":
			pageNumbers = tuple(settingsStore.parsePageList(conf["pageList"]) or ())
		return ocrWorker.JobSettings(
			outputFormat=conf["outputFormat"],
			keepLayout=conf["keepLayout"],
			addPageNumbers=conf["addPageNumbers"],
			keepPageNumbers=conf["keepPageNumbers"],
			keepLineBreaks=conf["keepLineBreaks"],
			blankLines=conf["blankLinesBetweenParagraphs"],
			cleanPunctuation=conf["cleanPunctuation"],
			removeRunningText=conf["removeRunningText"],
			singleColumn=conf["pageLayout"] == "single",
			convertFootnotes=conf["convertFootnotes"],
			fixVowels=conf["fixVowels"],
			useDictionary=conf["useDictionary"],
			enhanceImage=conf["enhanceImage"],
			accuracy=conf["accuracy"],
			markIndents=conf["markIndents"],
			indentStyle=conf["indentStyle"],
			dpi=conf["dpi"],
			pageFrom=pageFrom,
			pageTo=pageTo,
			pageNumbers=pageNumbers,
			resultFolder=conf["resultFolder"],
			resultName=conf["resultName"],
			useRec2=conf["useRec2"],
			threads=conf["threads"],
		)

	def _beginJob(self, path):
		if os.path.splitext(path)[1].lower() not in ocrWorker.SUPPORTED_EXTENSIONS:
			self._reportError(
				# Translators: Spoken when the chosen file is not a PDF or a supported image.
				_("This file type is not supported. Choose a PDF, PNG, JPG, BMP or TIFF file.")
			)
			return
		settingsStore.update(lastFolder=os.path.dirname(os.path.abspath(path)))
		try:
			self._startJob(path, self._askToResume(path))
		except Exception:
			logHandler.log.error("ThaiOCRPerfectMaker: could not start the conversion", exc_info=True)
			self._job = None
			self._closeDialog()
			self._reportError(self._errorText(ocrWorker.ERROR_OCR))

	def _askToResume(self, path):
		"""Saved progress of an unfinished conversion of this file, when the user wants to continue it, else None."""
		state = resumeStore.load(path, self._readJobSettings())
		if state is None:
			return None
		done = set(entry["number"] for entry in state["pages"])
		left = [number for number in state["selected"] if number not in done]
		if not left:
			resumeStore.clear(path)
			return None
		gui.mainFrame.prePopup()
		try:
			answer = gui.messageBox(
				# Translators: Question when a file whose conversion was stopped earlier is chosen again. {name} is the file, {done} the pages already converted, {total} all pages to convert, {page} the page where the conversion would continue.
				_("The conversion of {name} was stopped earlier. {done} of {total} pages are already converted. Continue from page {page}? Choose No to discard the saved progress and start again.").format(
					name=os.path.basename(path), done=len(done), total=len(state["selected"]), page=left[0]
				),
				# Translators: Title of the question about continuing an earlier conversion.
				_("Continue the conversion?"),
				wx.YES_NO | wx.ICON_QUESTION,
				gui.mainFrame,
			)
		finally:
			gui.mainFrame.postPopup()
		if answer == wx.YES:
			return state
		resumeStore.clear(path)
		return None

	def _startJob(self, path, resumeState=None):
		tones.beep(800, 100)
		self._dialog = progressDialog.OcrProgressDialog(gui.mainFrame, os.path.basename(path), self._onCancelRequested, self._onPauseRequested)
		gui.mainFrame.prePopup()
		self._dialog.showAndFocus()
		gui.mainFrame.postPopup()
		self._dialog.setProgress(0, self._statusText(ocrWorker.STAGE_LOADING, 0, 0))
		self._job = ocrWorker.OcrJob(path, self._readJobSettings(), self._progressFromWorker, self._doneFromWorker, resumeState)
		self._job.start()

	def _onCancelRequested(self):
		if self._job is None or self._job.isCancelled():
			return
		keeping = self._job.pagesRead > 0
		self._job.cancel()
		self._closeDialog()
		if keeping:
			# Translators: Spoken when the user stops the OCR conversion after some pages were finished. The finished pages are kept.
			ui.message(_("Conversion stopped. The finished pages are saved; choose the same file again to continue."))
		else:
			# Translators: Spoken when the user stops the OCR conversion before any page was finished.
			ui.message(_("Conversion stopped"))

	def _onPauseRequested(self):
		if self._job is None or self._job.isCancelled() or self._dialog is None:
			return
		if self._job.isPaused():
			self._job.resume()
			self._dialog.setPaused(False)
			# Translators: Spoken when the user continues a paused OCR conversion.
			ui.message(_("Resumed"))
		else:
			self._job.pause()
			self._dialog.setPaused(True)
			# Translators: Spoken when the user pauses the OCR conversion; the page being read is finished first.
			ui.message(_("Pausing after the current page"))

	def _progressFromWorker(self, job, page, total, stage, detail=None):
		wx.CallAfter(self._applyProgress, job, page, total, stage, detail)

	def _doneFromWorker(self, job, result):
		wx.CallAfter(self._applyResult, job, result)

	@staticmethod
	def _statusText(stage, page, total, detail=None):
		if stage == ocrWorker.STAGE_LOADING:
			# Translators: Status shown while the OCR models are loading.
			return _("Loading the OCR engine...")
		if stage == ocrWorker.STAGE_SAVING:
			# Translators: Status shown while the result text file is being written.
			return _("Saving the result file...")
		if stage == ocrWorker.STAGE_PAUSED:
			# Translators: Status in the OCR progress window while paused. {number} is the page that will be read next.
			return _("Paused before page {number}. Press Resume to continue.").format(number=detail if detail is not None else page)
		if stage == ocrWorker.STAGE_DOWNLOADING:
			name, fraction = detail
			# Translators: Status while an OCR component is downloaded. {name} is the package, {index} and {count} count the packages.
			return _("Downloading {name} ({index} of {count}): {percent}%").format(
				name=name, index=page, count=total, percent=int(fraction * 100)
			)
		percent = GlobalPlugin._percentFor(stage, page, total)
		if detail is not None and detail != page:
			# Translators: Status in the OCR progress window when only a range of pages is converted. {number} is the page of the file, {position} and {total} count the pages of the range.
			return _("Page {number} ({position} of {total}), {percent}%").format(number=detail, position=page, total=total, percent=percent)
		# Translators: Status in the OCR progress window. {page} and {total} are page numbers, {percent} a percentage.
		return _("Page {page} of {total}, {percent}%").format(page=page, total=total, percent=percent)

	@staticmethod
	def _percentFor(stage, page, total, detail=None):
		if stage == ocrWorker.STAGE_LOADING:
			return 0
		if stage == ocrWorker.STAGE_SAVING:
			return 99
		if stage == ocrWorker.STAGE_DOWNLOADING:
			return min(int(((page - 1) + detail[1]) * 100 / max(total, 1)), 99)
		pagesFinished = page - 1 if stage in (ocrWorker.STAGE_READING, ocrWorker.STAGE_PAUSED) else page
		return min(int(pagesFinished * 100 / max(total, 1)), 99)

	def _applyProgress(self, job, page, total, stage, detail=None):
		if job is not self._job or job.isCancelled() or self._dialog is None:
			return
		self._dialog.setProgress(self._percentFor(stage, page, total, detail), self._statusText(stage, page, total, detail))

	def _applyResult(self, job, result):
		if job is self._job:
			self._job = None
		if result.status == "cancelled" or job.isCancelled():
			return
		self._closeDialog()
		if result.status == "done":
			self._announceSuccess(result)
			return
		if result.errorCode == ocrWorker.ERROR_MISSING_LIBS:
			self._reportMissingLibs(result.detail)
			return
		self._reportError(self._errorText(result.errorCode))

	@staticmethod
	def _errorText(errorCode):
		texts = {
			# Translators: Spoken when the OCR components could not be downloaded.
			ocrWorker.ERROR_OFFLINE: _("The OCR components could not be downloaded. Check the internet connection and try again."),
			# Translators: Spoken when PyPI has no build of a component for this NVDA.
			ocrWorker.ERROR_UNSUPPORTED: _("No OCR component is available for this version of NVDA. See the NVDA log for details."),
			# Translators: Spoken when new OCR components were installed but this NVDA session already loaded older ones.
			ocrWorker.ERROR_RESTART: _("ThaiOCRPerfect Maker components were updated. Restart NVDA, then try again."),
			# Translators: Spoken when a downloaded component failed verification or could not be unpacked.
			ocrWorker.ERROR_DOWNLOAD: _("The downloaded OCR components could not be installed. Try again later."),
			# Translators: Spoken when the PDF or image could not be opened, for example a password protected PDF.
			ocrWorker.ERROR_OPEN: _("The file could not be opened. It may be damaged or protected by a password."),
			# Translators: Spoken when the chosen page range does not fit the file.
			ocrWorker.ERROR_RANGE: _("The page range is outside the file."),
			# Translators: Spoken when the result text file could not be saved.
			ocrWorker.ERROR_WRITE: _("The result file could not be saved."),
		}
		# Translators: Spoken when text recognition failed.
		return texts.get(errorCode) or _("Text recognition failed. See the NVDA log for details.")

	def _announceSuccess(self, result):
		tones.beep(1000, 80)
		core.callLater(160, tones.beep, 1000, 80)
		# Translators: Spoken when the conversion finished. {pages} is a number of pages, {path} the saved file.
		message = _("Conversion completed {pages} pages. Saved at {path}").format(pages=result.pageCount, path=result.outputPath)
		if result.suspicious:
			# Translators: Added to the spoken result of a conversion. {count} words look misspelled; the spelling check is run on the result file.
			message += " " + _("{count} suspicious words. Select the result file and press Alt+Windows+O to check them.").format(count=result.suspicious)
		core.callLater(500, ui.message, message)
		if settingsStore.load()["autoOpen"]:
			try:
				os.startfile(result.outputPath)
			except OSError:
				logHandler.log.debugWarning("ThaiOCRPerfectMaker: could not open the result file", exc_info=True)

	def _reportError(self, text):
		tones.beep(400, 300)
		core.callLater(400, ui.message, text)

	def _reportMissingLibs(self, names):
		logHandler.log.warning("ThaiOCRPerfectMaker: missing components: %s" % names)
		# Translators: Spoken when libraries required for OCR are not installed. {names} lists them.
		self._reportError(_("ThaiOCRPerfect Maker cannot start because required components are missing: {names}").format(names=names))

	def _closeDialog(self):
		dialog, self._dialog = self._dialog, None
		if dialog is None:
			return
		dialog.closeNow()
		returnWindow, self._returnWindow = self._returnWindow, 0
		if returnWindow and winUser.isWindow(returnWindow):
			winUser.setForegroundWindow(returnWindow)
