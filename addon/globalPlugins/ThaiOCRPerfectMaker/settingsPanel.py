# settingsPanel.py

import os

import addonHandler
import tones
import ui
import wx
from gui import guiHelper
from gui.message import MessageDialog
from gui.settingsDialogs import NVDASettingsDialog, SettingsPanel

from . import dictionary, resultFiles, settingsStore

addonHandler.initTranslation()

_CONFIRM_BEEP_HZ = 1000
_CONFIRM_BEEP_MS = 80


class ThaiOcrSettingsPanel(SettingsPanel):
	# Translators: Title of the ThaiOCRPerfectMaker category in NVDA settings.
	title = _("ThaiOCRPerfect Maker")

	def makeSettings(self, settingsSizer):
		conf = settingsStore.load()
		self._settingsSizer = settingsSizer
		topHelper = guiHelper.BoxSizerHelper(self, sizer=settingsSizer)
		# Translators: Label of the choice at the top of the ThaiOCRPerfectMaker settings that picks which settings are shown.
		self.sectionChoice = topHelper.addLabeledControl(
			_("&Section:"),
			wx.Choice,
			# Translators: Items of that choice. The second one is the tool that cuts pages out of a PDF file.
			choices=[_("OCR"), _("PDF Cutter")],
		)
		self.sectionChoice.SetSelection(0)
		self.sectionChoice.Bind(wx.EVT_CHOICE, self._onSectionChanged)
		self._ocrSizer = wx.BoxSizer(wx.VERTICAL)
		helper = guiHelper.BoxSizerHelper(self, sizer=self._ocrSizer)

		# Translators: Label of the result format choice in ThaiOCRPerfectMaker settings.
		self.formatChoice = helper.addLabeledControl(
			_("Save &as:"),
			wx.Choice,
			# Translators: Items of the result format choice.
			choices=[_("Text (.txt)"), _("Word (.docx)")],
		)
		self.formatChoice.SetSelection(settingsStore.OUTPUT_FORMATS.index(conf["outputFormat"]))
		self.formatChoice.Bind(wx.EVT_CHOICE, self._onFormatChanged)
		self._layoutHelper = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)
		# Translators: Checkbox shown when the result is saved as Word. Checked: the document follows the paper size, lines, columns and tables of the original.
		self.keepLayoutCheck = self._layoutHelper.addItem(wx.CheckBox(self, label=_("Keep the original page layout in Word")))
		self.keepLayoutCheck.SetValue(conf["keepLayout"])
		helper.addItem(self._layoutHelper.sizer)

		# Translators: Checkbox in ThaiOCRPerfectMaker settings.
		self.pageNumbersCheck = helper.addItem(wx.CheckBox(self, label=_("Add &page numbers")))
		self.pageNumbersCheck.SetValue(conf["addPageNumbers"])

		# Translators: Label of the choice that says which pages are converted.
		self.pageModeChoice = helper.addLabeledControl(
			_("Pa&ges:"),
			wx.Choice,
			# Translators: Items of the pages choice: every page, a range from one page to another, or a list of single pages.
			choices=[_("All"), _("Range"), _("Selected")],
		)
		self.pageModeChoice.SetSelection(settingsStore.PAGE_MODES.index(conf["pageMode"]))
		self.pageModeChoice.Bind(wx.EVT_CHOICE, self._onPageModeChanged)
		self._rangeHelper = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)
		# Translators: Label of the first page number field. Empty means the first page of the file.
		self.fromEdit = self._rangeHelper.addLabeledControl(_("&From page:"), wx.TextCtrl)
		self.fromEdit.SetValue(conf["pageFrom"])
		# Translators: Label of the last page number field. Empty means the last page of the file.
		self.toEdit = self._rangeHelper.addLabeledControl(_("&To page:"), wx.TextCtrl)
		self.toEdit.SetValue(conf["pageTo"])
		helper.addItem(self._rangeHelper.sizer)
		self._listHelper = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)
		# Translators: Label of the field for specific page numbers, for example 5, 10, 15, 20.
		self.listEdit = self._listHelper.addLabeledControl(_("Page &list (5, 10, 15):"), wx.TextCtrl)
		self.listEdit.SetValue(conf["pageList"])
		helper.addItem(self._listHelper.sizer)
		self._keepHelper = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)
		# Translators: Checkbox shown for a page range or a page list. Checked: the result shows the page numbers of the original file. Unchecked: the pages are numbered from 1.
		self.keepPagesCheck = self._keepHelper.addItem(wx.CheckBox(self, label=_("Keep original page numbers")))
		self.keepPagesCheck.SetValue(conf["keepPageNumbers"])
		helper.addItem(self._keepHelper.sizer)

		# Translators: Checkbox in ThaiOCRPerfectMaker settings.
		self.lineBreaksCheck = helper.addItem(wx.CheckBox(self, label=_("&Keep line breaks")))
		self.lineBreaksCheck.SetValue(conf["keepLineBreaks"])

		# Translators: Checkbox in ThaiOCRPerfectMaker settings; an indented line of the original then starts with the indentation chosen below.
		self.indentCheck = helper.addItem(wx.CheckBox(self, label=_("&Indent paragraphs")))
		self.indentCheck.SetValue(conf["markIndents"])
		self.indentCheck.Bind(wx.EVT_CHECKBOX, self._onIndentToggled)
		# Translators: Label of the choice of what an indented line starts with.
		self.indentStyleChoice = helper.addLabeledControl(
			_("Indent &with:"),
			wx.Choice,
			# Translators: Items of that choice: two spaces, or one Tab character.
			choices=[_("Two spaces"), _("Tab")],
		)
		self.indentStyleChoice.SetSelection(settingsStore.INDENT_STYLES.index(conf["indentStyle"]))
		self.indentStyleChoice.Enable(conf["markIndents"])

		# Translators: Checkbox in ThaiOCRPerfectMaker settings.
		self.blankLinesCheck = helper.addItem(wx.CheckBox(self, label=_("&Blank line between paragraphs")))
		self.blankLinesCheck.SetValue(conf["blankLinesBetweenParagraphs"])

		# Translators: Checkbox in ThaiOCRPerfectMaker settings.
		self.cleanCheck = helper.addItem(wx.CheckBox(self, label=_("&Clean up symbols")))
		self.cleanCheck.SetValue(conf["cleanPunctuation"])

		# Translators: Checkbox in ThaiOCRPerfectMaker settings.
		self.runningTextCheck = helper.addItem(wx.CheckBox(self, label=_("&Remove headers and footers")))
		self.runningTextCheck.SetValue(conf["removeRunningText"])

		# Translators: Label of the page layout choice in ThaiOCRPerfectMaker settings.
		self.layoutChoice = helper.addLabeledControl(
			_("C&olumns:"),
			wx.Choice,
			# Translators: Items of the page layout choice. Single column never swaps lines between columns.
			choices=[_("Auto"), _("One column")],
		)
		self.layoutChoice.SetSelection(settingsStore.PAGE_LAYOUTS.index(conf["pageLayout"]))

		# Translators: Label of the scan clean-up choice in ThaiOCRPerfectMaker settings.
		self.enhanceChoice = helper.addLabeledControl(
			_("&Enhance image:"),
			wx.Choice,
			# Translators: Items of the scan clean-up choice; automatic white balance is applied only to pages that need it.
			choices=[_("Off"), _("Auto"), _("Always")],
		)
		self.enhanceChoice.SetSelection(settingsStore.ENHANCE_MODES.index(conf["enhanceImage"]))

		# Translators: Label of the accuracy choice in ThaiOCRPerfectMaker settings.
		self.accuracyChoice = helper.addLabeledControl(
			_("Acc&uracy:"),
			wx.Choice,
			# Translators: Items of the accuracy choice. Best reads every page at three sizes and Maximum at five, and each line is compared; that is about three and five times slower.
			choices=[_("Fast"), _("Normal"), _("High"), _("Highest")],
		)
		self.accuracyChoice.SetSelection(settingsStore.ACCURACY_MODES.index(conf["accuracy"]))

		# Translators: Label of a number field in ThaiOCRPerfectMaker settings; the value is the resolution used to render PDF pages.
		self.dpiSpin = helper.addLabeledControl(
			_("PDF resolution (&DPI):"), wx.SpinCtrl, min=100, max=400, initial=conf["dpi"]
		)

		# Translators: Label above the result folder field in ThaiOCRPerfectMaker settings.
		helper.addItem(wx.StaticText(self, label=_("Sa&ve folder (empty = same folder):")))
		# Translators: Button that opens a folder chooser, and the title of that chooser.
		pathHelper = guiHelper.PathSelectionHelper(self, _("Browse..."), _("Select folder"))
		self.folderEdit = helper.addItem(pathHelper).pathControl
		self.folderEdit.SetValue(conf["resultFolder"])

		# Translators: Label of the result file name field; the placeholders must stay in English.
		self.nameEdit = helper.addLabeledControl(
			_("File &name ({filename}, {ext}, {date}, {time}):"), wx.TextCtrl
		)
		self.nameEdit.SetValue(conf["resultName"])

		# Translators: Checkbox in ThaiOCRPerfectMaker settings.
		self.autoOpenCheck = helper.addItem(wx.CheckBox(self, label=_("Open file w&hen done")))
		self.autoOpenCheck.SetValue(conf["autoOpen"])

		# Translators: Checkbox in ThaiOCRPerfectMaker settings; rec2 is the name of a model file.
		self.rec2Check = helper.addItem(
			wx.CheckBox(self, label=_("Sans-serif fonts (Kanit, Pro&mpt)"))
		)
		self.rec2Check.SetValue(conf["useRec2"])

		# Translators: Label of a number field in ThaiOCRPerfectMaker settings.
		self.threadsSpin = helper.addLabeledControl(_("Threads (1-4):"), wx.SpinCtrl, min=1, max=4, initial=conf["threads"])

		# Translators: Checkbox in ThaiOCRPerfectMaker settings; the two Thai vowels are often confused by the recognizer.
		self.vowelsCheck = helper.addItem(wx.CheckBox(self, label=_("Fi&x vowels from the document")))
		self.vowelsCheck.SetValue(conf["fixVowels"])

		# Translators: Checkbox in ThaiOCRPerfect Maker settings; the dictionary is a list of Thai words used to choose between readings.
		self.dictionaryCheck = helper.addItem(wx.CheckBox(self, label=_("Use Thai dictionar&y")))
		self.dictionaryCheck.SetValue(conf["useDictionary"])

		# Translators: Label of the field where new dictionary words are typed, one word per line.
		self.newWordsEdit = helper.addLabeledControl(
			_("New words (one per line):"), wx.TextCtrl, style=wx.TE_MULTILINE, size=(-1, 90)
		)
		# Translators: Button in ThaiOCRPerfect Maker settings that adds the typed words to the user dictionary file.
		self.addWordsButton = helper.addItem(wx.Button(self, label=_("Add to dictionary")))
		self.addWordsButton.Bind(wx.EVT_BUTTON, self._onAddWords)

		# Translators: Checkbox in ThaiOCRPerfectMaker settings; footnotes are the small notes at the bottom of a page. This is the last control of the panel.
		self.footnotesCheck = helper.addItem(wx.CheckBox(self, label=_("Convert footnotes")))
		self.footnotesCheck.SetValue(conf["convertFootnotes"])

		topHelper.addItem(self._ocrSizer)
		self._makeCutterSettings(topHelper, conf)
		self._showSection()

	def _makeCutterSettings(self, topHelper, conf):
		self._cutSizer = wx.BoxSizer(wx.VERTICAL)
		cutHelper = guiHelper.BoxSizerHelper(self, sizer=self._cutSizer)
		# Translators: Label of the choice of how the PDF Cutter selects pages.
		self.cutModeChoice = cutHelper.addLabeledControl(
			_("&Cut:"),
			wx.Choice,
			# Translators: Items of the PDF Cutter mode choice: a range of pages, or specific pages and ranges such as 5-10, 14, 20.
			choices=[_("Range"), _("Selected")],
		)
		self.cutModeChoice.SetSelection(settingsStore.CUT_MODES.index(conf["cutMode"]))
		self.cutModeChoice.Bind(wx.EVT_CHOICE, self._onCutModeChanged)
		# Translators: Label of the choice of what the PDF Cutter does with the selected pages.
		self.cutResultChoice = cutHelper.addLabeledControl(
			_("&Keep:"),
			wx.Choice,
			# Translators: Items of that choice: the new file holds only the selected pages, or every page except them.
			choices=[_("Selected pages"), _("All except selected")],
		)
		self.cutResultChoice.SetSelection(settingsStore.CUT_RESULTS.index(conf["cutResult"]))
		self._cutRangeHelper = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)
		# Translators: Label of the first page field of the PDF Cutter. Empty means the first page of the file.
		self.cutFromEdit = self._cutRangeHelper.addLabeledControl(_("&From page:"), wx.TextCtrl)
		self.cutFromEdit.SetValue(conf["cutFrom"])
		# Translators: Label of the last page field of the PDF Cutter. Empty means the last page of the file.
		self.cutToEdit = self._cutRangeHelper.addLabeledControl(_("&To page:"), wx.TextCtrl)
		self.cutToEdit.SetValue(conf["cutTo"])
		cutHelper.addItem(self._cutRangeHelper.sizer)
		self._cutListHelper = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)
		# Translators: Label of the field for specific pages of the PDF Cutter, for example 5-10, 14, 20.
		self.cutListEdit = self._cutListHelper.addLabeledControl(_("&Pages (5-10, 14, 20):"), wx.TextCtrl)
		self.cutListEdit.SetValue(conf["cutList"])
		cutHelper.addItem(self._cutListHelper.sizer)
		topHelper.addItem(self._cutSizer)

	def _onIndentToggled(self, evt):
		self.indentStyleChoice.Enable(self.indentCheck.GetValue())

	def _cutterShown(self):
		return self.sectionChoice.GetSelection() == 1

	def _showSection(self):
		cutter = self._cutterShown()
		self._settingsSizer.Show(self._ocrSizer, show=not cutter, recursive=True)
		self._settingsSizer.Show(self._cutSizer, show=cutter, recursive=True)
		self._showPageFields()
		self._showCutFields()

	def _showPageFields(self):
		if not self._cutterShown():
			mode = settingsStore.PAGE_MODES[self.pageModeChoice.GetSelection()]
			self._ocrSizer.Show(self._rangeHelper.sizer, show=mode == "range", recursive=True)
			self._ocrSizer.Show(self._listHelper.sizer, show=mode == "list", recursive=True)
			self._ocrSizer.Show(self._keepHelper.sizer, show=mode in ("range", "list"), recursive=True)
			isWord = settingsStore.OUTPUT_FORMATS[self.formatChoice.GetSelection()] == "docx"
			self._ocrSizer.Show(self._layoutHelper.sizer, show=isWord, recursive=True)
		self._settingsSizer.Layout()
		self.Layout()

	def _showCutFields(self):
		if self._cutterShown():
			mode = settingsStore.CUT_MODES[self.cutModeChoice.GetSelection()]
			self._cutSizer.Show(self._cutRangeHelper.sizer, show=mode == "range", recursive=True)
			self._cutSizer.Show(self._cutListHelper.sizer, show=mode == "list", recursive=True)
		self._settingsSizer.Layout()
		self.Layout()

	def _onSectionChanged(self, evt):
		self._showSection()

	def _onCutModeChanged(self, evt):
		self._showCutFields()

	def _onFormatChanged(self, evt):
		self._showPageFields()

	def _onPageModeChanged(self, evt):
		self._showPageFields()

	def _onAddWords(self, evt):
		words = self.newWordsEdit.GetValue().splitlines()
		if not any(word.strip() for word in words):
			# Translators: Error shown when the user presses the add words button with nothing typed.
			self._alert(_("Type at least one word first."), self.newWordsEdit)
			return
		try:
			added, known, ignored = dictionary.addWords(words)
		except OSError:
			# Translators: Error shown when the user dictionary file could not be written.
			self._alert(_("The words could not be saved."), self.newWordsEdit)
			return
		self.newWordsEdit.SetValue("")
		tones.beep(_CONFIRM_BEEP_HZ, _CONFIRM_BEEP_MS)
		# Translators: Spoken after words were added to the dictionary. {added} new words were saved, {known} were already in it, {ignored} had no Thai letters.
		ui.message(_("{added} words added, {known} already in the dictionary, {ignored} ignored.").format(added=added, known=known, ignored=ignored))
		self.newWordsEdit.SetFocus()

	def _alert(self, message, control):
		# Translators: Title of an error message in ThaiOCRPerfectMaker settings.
		MessageDialog.alert(message, _("ThaiOCRPerfect Maker"), self)
		control.SetFocus()
		return False

	def _rangeFieldsValid(self):
		fields = []
		for edit in (self.fromEdit, self.toEdit):
			text = edit.GetValue().strip()
			if text and (not text.isascii() or not text.isdigit() or int(text) < 1):
				# Translators: Error shown when a page number field holds something other than a positive number.
				return self._alert(_("Page numbers must be whole numbers of 1 or more."), edit)
			fields.append(int(text) if text else None)
		if fields[0] and fields[1] and fields[0] > fields[1]:
			# Translators: Error shown when the first page of the range is after the last page.
			return self._alert(_("The first page of the range must not be after the last page."), self.fromEdit)
		return True

	def _listFieldValid(self):
		if settingsStore.parsePageList(self.listEdit.GetValue()) is None:
			# Translators: Error shown when the list of specific pages is empty or holds something that is not a page number.
			return self._alert(_("Type the page numbers to convert, separated by commas, for example 5, 10, 15, 20."), self.listEdit)
		return True

	def _cutFieldsValid(self):
		mode = settingsStore.CUT_MODES[self.cutModeChoice.GetSelection()]
		if mode == "list":
			if settingsStore.parsePageList(self.cutListEdit.GetValue()) is None:
				# Translators: Error shown when the PDF Cutter page list is empty or holds something that is not a page number.
				return self._alert(_("Type the pages to cut, for example 5-10, 14, 20."), self.cutListEdit)
			return True
		numbers = []
		for edit in (self.cutFromEdit, self.cutToEdit):
			text = edit.GetValue().strip()
			if text and (not text.isascii() or not text.isdigit() or int(text) < 1):
				return self._alert(_("Page numbers must be whole numbers of 1 or more."), edit)
			numbers.append(int(text) if text else None)
		if numbers[0] and numbers[1] and numbers[0] > numbers[1]:
			return self._alert(_("The first page of the range must not be after the last page."), self.cutFromEdit)
		return True

	def isValid(self):
		if self._cutterShown():
			return self._cutFieldsValid()
		mode = settingsStore.PAGE_MODES[self.pageModeChoice.GetSelection()]
		if mode == "range" and not self._rangeFieldsValid():
			return False
		if mode == "list" and not self._listFieldValid():
			return False
		folder = self.folderEdit.GetValue().strip()
		if folder and not os.path.isdir(folder):
			# Translators: Error shown when the chosen result folder does not exist.
			return self._alert(_("The result folder does not exist."), self.folderEdit)
		template = self.nameEdit.GetValue().strip()
		if not template or not resultFiles.sanitizeFileName(template.replace("{", "").replace("}", "")):
			# Translators: Error shown when the result file name field is empty or unusable.
			return self._alert(_("The result file name is empty or contains only characters that Windows does not allow."), self.nameEdit)
		return True

	def onSave(self):
		conf = settingsStore.load()
		conf.update(
			outputFormat=settingsStore.OUTPUT_FORMATS[self.formatChoice.GetSelection()],
			keepLayout=self.keepLayoutCheck.GetValue(),
			addPageNumbers=self.pageNumbersCheck.GetValue(),
			pageMode=settingsStore.PAGE_MODES[self.pageModeChoice.GetSelection()],
			pageFrom=self.fromEdit.GetValue().strip(),
			pageTo=self.toEdit.GetValue().strip(),
			pageList=self.listEdit.GetValue().strip(),
			keepPageNumbers=self.keepPagesCheck.GetValue(),
			keepLineBreaks=self.lineBreaksCheck.GetValue(),
			blankLinesBetweenParagraphs=self.blankLinesCheck.GetValue(),
			cleanPunctuation=self.cleanCheck.GetValue(),
			removeRunningText=self.runningTextCheck.GetValue(),
			pageLayout=settingsStore.PAGE_LAYOUTS[self.layoutChoice.GetSelection()],
			enhanceImage=settingsStore.ENHANCE_MODES[self.enhanceChoice.GetSelection()],
			accuracy=settingsStore.ACCURACY_MODES[self.accuracyChoice.GetSelection()],
			markIndents=self.indentCheck.GetValue(),
			indentStyle=settingsStore.INDENT_STYLES[self.indentStyleChoice.GetSelection()],
			dpi=self.dpiSpin.GetValue(),
			resultFolder=self.folderEdit.GetValue().strip(),
			resultName=self.nameEdit.GetValue().strip(),
			autoOpen=self.autoOpenCheck.GetValue(),
			useRec2=self.rec2Check.GetValue(),
			threads=self.threadsSpin.GetValue(),
			fixVowels=self.vowelsCheck.GetValue(),
			useDictionary=self.dictionaryCheck.GetValue(),
			convertFootnotes=self.footnotesCheck.GetValue(),
			cutMode=settingsStore.CUT_MODES[self.cutModeChoice.GetSelection()],
			cutResult=settingsStore.CUT_RESULTS[self.cutResultChoice.GetSelection()],
			cutFrom=self.cutFromEdit.GetValue().strip(),
			cutTo=self.cutToEdit.GetValue().strip(),
			cutList=self.cutListEdit.GetValue().strip(),
		)
		settingsStore.save(conf)


def registerPanel():
	if ThaiOcrSettingsPanel not in NVDASettingsDialog.categoryClasses:
		NVDASettingsDialog.categoryClasses.append(ThaiOcrSettingsPanel)


def unregisterPanel():
	if ThaiOcrSettingsPanel in NVDASettingsDialog.categoryClasses:
		NVDASettingsDialog.categoryClasses.remove(ThaiOcrSettingsPanel)
