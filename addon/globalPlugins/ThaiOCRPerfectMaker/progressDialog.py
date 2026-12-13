# progressDialog.py

import addonHandler
import wx
from gui import guiHelper

addonHandler.initTranslation()


class OcrProgressDialog(wx.Dialog):
	"""Modeless progress window; read-only fields stay reachable with Tab so a screen reader user can read them."""

	def __init__(self, parent, fileName, onCancel, onPause=None):
		# Translators: Title of the window that shows the progress of a Thai OCR conversion.
		super().__init__(parent, title=_("ThaiOCRPerfect Maker"), style=wx.CAPTION | wx.SYSTEM_MENU)
		self._onCancel = onCancel
		self._onPause = onPause
		self._closing = False
		mainSizer = wx.BoxSizer(wx.VERTICAL)
		helper = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)
		# Translators: Label of the list in the OCR progress window. Its first item is the file name, its second the current page and percentage; Up and Down Arrow read them.
		self.detailList = helper.addLabeledControl(
			_("&Progress details:"),
			wx.ListBox,
			# Translators: First item of the progress list; {name} is the file being converted.
			choices=[_("File: {name}").format(name=fileName), _("Starting...")],
			size=(420, 60),
		)
		self.detailList.SetSelection(1)
		# Translators: Label of the progress bar in the OCR progress window.
		helper.addItem(wx.StaticText(self, label=_("Progress bar:")))
		self.gauge = helper.addItem(wx.Gauge(self, range=100, size=(420, -1)))
		# Translators: Label of the button that pauses the running OCR conversion.
		self._pauseLabel = _("&Pause")
		# Translators: Label of the same button while the conversion is paused; it continues the conversion.
		self._resumeLabel = _("&Resume")
		self.pauseButton = wx.Button(self, label=self._pauseLabel)
		helper.addItem(self.pauseButton)
		# Translators: Label of the button that stops the running OCR conversion and keeps the finished pages for later.
		self.cancelButton = wx.Button(self, wx.ID_CANCEL, label=_("&Stop"))
		helper.addItem(self.cancelButton)
		mainSizer.Add(helper.sizer, border=guiHelper.BORDER_FOR_DIALOGS, flag=wx.ALL)
		self.SetSizerAndFit(mainSizer)
		self.CentreOnScreen()
		self.cancelButton.Bind(wx.EVT_BUTTON, self._onCancelClicked)
		self.pauseButton.Bind(wx.EVT_BUTTON, self._onPauseClicked)
		self.Bind(wx.EVT_CLOSE, self._onCloseRequested)
		self.Bind(wx.EVT_ACTIVATE, self._onActivated)
		self.SetEscapeId(wx.ID_CANCEL)

	def showAndFocus(self):
		self.Show()
		self.Raise()
		self.detailList.SetFocus()

	def setProgress(self, percent, statusText):
		if self._closing:
			return
		self.detailList.SetString(1, statusText)
		self.gauge.SetValue(max(0, min(100, int(percent))))

	def _onActivated(self, evt):
		# Returning to the window (for example with Alt+Tab) would otherwise land on a button; the page is read from the list.
		evt.Skip()
		if evt.GetActive() and not self._closing:
			wx.CallAfter(self._focusDetails)

	def _focusDetails(self):
		if not self._closing and self.IsShown():
			self.detailList.SetFocus()

	def setPaused(self, paused):
		if self._closing:
			return
		self.pauseButton.SetLabel(self._resumeLabel if paused else self._pauseLabel)

	def _onPauseClicked(self, evt):
		if self._closing or self._onPause is None:
			return
		self._onPause()

	def _onCancelClicked(self, evt):
		if self._closing:
			return
		self._onCancel()

	def _onCloseRequested(self, evt):
		if self._closing:
			evt.Skip()
			return
		self._onCancel()

	def closeNow(self):
		if self._closing:
			return
		self._closing = True
		self.Destroy()
