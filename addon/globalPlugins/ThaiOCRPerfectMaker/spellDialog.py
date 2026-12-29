# spellDialog.py

import datetime
import os

import addonHandler
import gui
import tones
import ui
import wx
from gui import guiHelper

from . import corrections, dictionary, spellCheck

addonHandler.initTranslation()

_CONFIRM_BEEP_HZ = 1000
_CONFIRM_BEEP_MS = 80
_FREQUENT_WORD = 5


class SpellDialog(wx.Dialog):
	"""Lists the suspicious words of one document, with the sentence they are in and spellings to choose from.

	Every correction is written to the file at once, so the list always matches the file on disk. Enter in either list,
	the Actions button and the context menu all run the same actions.
	"""

	def __init__(self, parent, document, issues):
		# Translators: Title of the spelling error window.
		super().__init__(parent, title=_("Spelling errors"), style=wx.CAPTION | wx.SYSTEM_MENU | wx.RESIZE_BORDER)
		self._document = document
		self._issues = issues
		self._ignored = set()
		mainSizer = wx.BoxSizer(wx.VERTICAL)
		helper = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)
		# Translators: Label of the list of suspicious words in the spelling error window.
		self.wordList = helper.addLabeledControl(_("&Misspelled words:"), wx.ListBox, choices=[], size=(520, 150))
		# Translators: Label of the read-only field that shows the sentence of the selected word, with its page and line.
		self.contextBox = helper.addLabeledControl(
			_("&Sentence:"), wx.TextCtrl, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(520, 90)
		)
		# Translators: Label of the list of spellings proposed for the selected word.
		self.suggestionList = helper.addLabeledControl(_("S&uggestions:"), wx.ListBox, choices=[], size=(520, 110))
		# Translators: Label of the field where the user types the right spelling of the selected word by hand.
		self.editBox = helper.addLabeledControl(_("Edit &field:"), wx.TextCtrl, style=wx.TE_PROCESS_ENTER, size=(520, -1))
		# Translators: Button shown only while the edit field holds text; it puts the typed spelling in the document instead of a suggestion.
		self.replaceButton = wx.Button(self, label=_("&Replace with the edit field text"))
		helper.addItem(self.replaceButton)
		self.replaceButton.Hide()
		buttons = wx.BoxSizer(wx.HORIZONTAL)
		# Translators: Button that saves all listed spelling errors to a text file next to the checked file.
		self.reportButton = wx.Button(self, label=_("Save &report spelling error"))
		# Translators: Button that opens the menu of actions of the spelling error window.
		self.actionsButton = wx.Button(self, label=_("A&ctions..."))
		self.okButton = wx.Button(self, wx.ID_OK)
		self.cancelButton = wx.Button(self, wx.ID_CANCEL)
		for button in (self.reportButton, self.actionsButton, self.okButton, self.cancelButton):
			buttons.Add(button, flag=wx.RIGHT, border=guiHelper.SPACE_BETWEEN_BUTTONS_HORIZONTAL)
		helper.addItem(buttons)
		mainSizer.Add(helper.sizer, border=guiHelper.BORDER_FOR_DIALOGS, flag=wx.ALL | wx.EXPAND, proportion=1)
		self.SetSizerAndFit(mainSizer)
		self.CentreOnScreen()
		self.SetEscapeId(wx.ID_NONE)
		self.wordList.Bind(wx.EVT_LISTBOX, self._onWordSelected)
		self.wordList.Bind(wx.EVT_CONTEXT_MENU, self._onMenuRequested)
		self.suggestionList.Bind(wx.EVT_CONTEXT_MENU, self._onMenuRequested)
		self.suggestionList.Bind(wx.EVT_LISTBOX_DCLICK, lambda evt: self._accept())
		self.actionsButton.Bind(wx.EVT_BUTTON, self._onActionsButton)
		self.reportButton.Bind(wx.EVT_BUTTON, lambda evt: self._saveReport())
		self.replaceButton.Bind(wx.EVT_BUTTON, lambda evt: self._accept())
		self.editBox.Bind(wx.EVT_TEXT, self._onEditText)
		self.okButton.Bind(wx.EVT_BUTTON, self._onClose)
		self.cancelButton.Bind(wx.EVT_BUTTON, self._onClose)
		self.Bind(wx.EVT_CLOSE, self._onClose)
		# Keys are handled here because a dialog gives Enter to its default button before a list sees it.
		self.Bind(wx.EVT_CHAR_HOOK, self._onCharHook)
		self._bindShortcuts()
		self._fill(0)

	# ----------------------------------------------------------------------------------------------- content

	def _fill(self, selectIndex):
		self.wordList.Set([issue.word for issue in self._issues])
		if self._issues:
			self.wordList.SetSelection(max(0, min(selectIndex, len(self._issues) - 1)))
		self._showSelection()

	def _selected(self):
		index = self.wordList.GetSelection()
		if index == wx.NOT_FOUND or index >= len(self._issues):
			return None
		return self._issues[index]

	def _showSelection(self):
		issue = self._selected()
		self.suggestionList.Clear()
		self.editBox.ChangeValue("")
		self._showReplaceButton(False)
		if issue is None:
			self.contextBox.SetValue("")
			return
		index = issue.places[0][0]
		page = self._document.pageOf(index)
		if page:
			# Translators: Start of the sentence field. {page} and {line} say where the word is, {count} how many times it occurs.
			place = _("Page {page}, line {line}, found {count} times.").format(page=page, line=index + 1, count=issue.count)
		else:
			# Translators: Start of the sentence field when the document has no page numbers.
			place = _("Line {line}, found {count} times.").format(line=index + 1, count=issue.count)
		text = place + "\n" + self._document.paragraphs[index]
		if issue.note:
			# Translators: Added to the sentence field for a word that the dictionary knows but the document spells otherwise far more often. {word} is that spelling, {count} how often the document uses it.
			text += "\n" + _("Rare spelling: the document uses {word} {count} times.").format(word=issue.note[0], count=issue.note[1])
		self.contextBox.SetValue(text)
		suggestions = spellCheck.ensureSuggestions(self._document, issue)
		if suggestions:
			self.suggestionList.Set(suggestions)
		else:
			# Translators: Shown in the list of suggestions when no dictionary word is similar to the selected word.
			self.suggestionList.Set([_("No suggestion")])
		self.suggestionList.SetSelection(0)

	def _onWordSelected(self, evt):
		self._showSelection()

	def _typedSpelling(self):
		return self.editBox.GetValue().strip()

	def _showReplaceButton(self, shown):
		if self.replaceButton.IsShown() == shown:
			return
		self.replaceButton.Show(shown)
		self.Layout()
		best = self.GetSizer().ComputeFittingWindowSize(self)
		current = self.GetSize()
		self.SetSize((max(current.width, best.width), max(current.height, best.height)))

	def _onEditText(self, evt):
		self._showReplaceButton(bool(self._typedSpelling()) and self._selected() is not None)
		evt.Skip()

	def _rebuild(self, keepIndex):
		self._issues = spellCheck.findIssues(self._document, self._ignored)
		self._fill(keepIndex)

	def _say(self, message):
		if self._issues:
			# Translators: Spoken after a change in the spelling error window. {message} says what was done, {count} words are still listed.
			ui.message(_("{message}. {count} words left").format(message=message, count=len(self._issues)))
		else:
			# Translators: Spoken when the last suspicious word was dealt with.
			ui.message(_("{message}. No more spelling errors").format(message=message))

	def _confirm(self):
		tones.beep(_CONFIRM_BEEP_HZ, _CONFIRM_BEEP_MS)

	def _writeEdits(self, edits):
		"""Changes the document and saves the file. False when the file could not be written."""
		self._document.applyEdits(edits)
		try:
			self._document.save()
		except OSError:
			# Translators: Spoken when the corrected file could not be written, for example because it is open elsewhere.
			ui.message(_("The corrected file could not be saved."))
			return False
		return True

	# ----------------------------------------------------------------------------------------------- actions

	def _chosenSpelling(self, issue):
		typed = self._typedSpelling()
		if typed and issue is self._selected():
			return typed
		suggestions = spellCheck.ensureSuggestions(self._document, issue)
		if not suggestions:
			return None
		index = self.suggestionList.GetSelection() if issue is self._selected() else 0
		if index == wx.NOT_FOUND or index >= len(suggestions):
			index = 0
		return suggestions[index]

	def _accept(self):
		issue = self._selected()
		if issue is None:
			return
		spelling = self._chosenSpelling(issue)
		if spelling is None:
			# Translators: Spoken when a correction is asked for a word without any suggestion.
			ui.message(_("No suggestion for this word"))
			return
		if spelling == issue.word and not issue.rewrite:
			# Translators: Spoken when the text typed in the edit field is the same as the misspelled word.
			ui.message(_("The edit field holds the same spelling"))
			return
		if not self._writeEdits(spellCheck.editsFor([issue], {issue.word: spelling})):
			return
		if issue.kind == spellCheck.KIND_UNKNOWN and not issue.rewrite:
			corrections.learn(issue.word, spelling)
		self._confirm()
		self._rebuild(self.wordList.GetSelection())
		# Translators: Spoken after a word was corrected. {word} is the new spelling.
		self._say(_("Corrected to {word}").format(word=spelling))

	def _edit(self):
		"""Asks for a spelling to look for and shows the dictionary words close to it; the document is not changed."""
		issue = self._selected()
		if issue is None:
			return
		dialog = wx.TextEntryDialog(
			self,
			# Translators: Prompt of the window that opens from the Edit menu item. The user changes the selected word, for example by adding the letters that were lost, and suggestions are found for the new text.
			_("Change the word, for example add the missing letters. Suggestions are found for the new text."),
			# Translators: Title of that window.
			_("Edit word"),
			issue.word,
		)
		try:
			if dialog.ShowModal() != wx.ID_OK:
				return
			typed = dialog.GetValue()
		finally:
			dialog.Destroy()
		suggestions = spellCheck.reconsider(self._document, issue, typed)
		if suggestions is None:
			# Translators: Spoken when the Edit window was closed with OK but nothing new was typed.
			ui.message(_("The word was not changed"))
			return
		position = self.wordList.GetSelection()
		if position != wx.NOT_FOUND:
			self.wordList.SetString(position, issue.word)
		self._showSelection()
		self.suggestionList.SetFocus()
		if suggestions:
			# Translators: Spoken after the Edit window. {count} suggestions were found for the typed text.
			ui.message(_("{count} suggestions").format(count=len(suggestions)))
		else:
			# Translators: Spoken after the Edit window when no dictionary word is close to the typed text.
			ui.message(_("No suggestion"))

	def _ignore(self):
		issue = self._selected()
		if issue is None:
			return
		# A word typed in the Edit window is the one that is saved; the listed stretch is only hidden for this session.
		self._ignored.add(issue.word)
		corrections.ignore(issue.typed or issue.word)
		self._rebuild(self.wordList.GetSelection())
		self._focusList()
		# Translators: Spoken after a word was marked as correct with Ignore. It is kept, so it is not listed again in any document.
		self._say(_("Marked as correct. It will not be listed again in any document"))

	def _focusList(self):
		"""The next word takes the place of the one that went; the list keeps the keyboard so the next key works on it."""
		if self._issues:
			self.wordList.SetFocus()

	def _remove(self):
		issue = self._selected()
		if issue is None:
			return
		if not self._writeEdits(spellCheck.editsFor([issue], {issue.word: ""})):
			return
		self._confirm()
		self._rebuild(self.wordList.GetSelection())
		self._focusList()
		# Translators: Spoken after a word was deleted from the document.
		self._say(_("Removed"))

	def _addToDictionary(self):
		issue = self._selected()
		if issue is not None:
			if issue.typed:
				self._ignored.add(issue.word)
			self._addWords([issue.typed or issue.word])

	def _addFrequent(self):
		words = [issue.word for issue in self._issues if issue.kind == spellCheck.KIND_UNKNOWN and issue.count >= _FREQUENT_WORD]
		if not words:
			# Translators: Spoken when no listed word occurs often enough to be added in one step.
			ui.message(_("No word occurs {count} times or more").format(count=_FREQUENT_WORD))
			return
		answer = gui.messageBox(
			# Translators: Explains the command that adds frequent words to the dictionary, then asks to continue. {words} is how many words are added, {count} the least number of times each occurs in the document.
			_(
				"This adds {words} listed words that occur {count} times or more in this document to your dictionary, for example: {examples}. "
				"A word that occurs so often is most likely a name or a special term, not a typing mistake. "
				"OCR and later checks will recognize the added words and no longer list them. "
				"The document itself is not changed. Add them?"
			).format(words=len(words), count=_FREQUENT_WORD, examples=", ".join(words[:5])),
			# Translators: Title of that question.
			_("Add frequent words to the dictionary"),
			wx.YES_NO | wx.ICON_QUESTION,
			self,
		)
		if answer != wx.YES:
			return
		self._addWords(words)

	def _addWords(self, words):
		try:
			added = dictionary.addWords(words, keepKnown=True)[0]
		except OSError:
			# Translators: Spoken when the user dictionary file could not be written.
			ui.message(_("The words could not be saved."))
			return
		if not added:
			# Translators: Spoken when nothing could be added to the dictionary, for example for a stray symbol. Ignore is the command for such a word.
			ui.message(_("Nothing was added. Use Ignore for this item"))
			return
		spellCheck.clearCache()
		self._confirm()
		self._rebuild(self.wordList.GetSelection())
		self._focusList()
		# Translators: Spoken after words were added to the user dictionary.
		self._say(_("Added to the dictionary"))

	def _reportPath(self):
		folder, name = os.path.split(self._document.path)
		# Translators: Added to the checked file name to name the saved list of spelling errors, for example book_spelling_errors.txt.
		stem = os.path.join(folder, os.path.splitext(name)[0] + _("_spelling_errors"))
		path = stem + ".txt"
		number = 2
		while os.path.exists(path):
			path = "%s_%d.txt" % (stem, number)
			number += 1
		return path

	def _reportLines(self, issues, document):
		name = os.path.basename(document.path)
		# Translators: First lines of the saved spelling error report. {file} is the checked file, {count} the number of listed words, {date} when the report was made.
		lines = [_("Spelling errors in {file}").format(file=name), _("{count} words, saved {date}").format(count=len(issues), date=datetime.datetime.now().strftime("%Y-%m-%d %H:%M")), ""]
		for number, issue in enumerate(issues, 1):
			# Translators: One entry of the saved report. {number} is its position, {word} the misspelled word, {count} how many times it occurs.
			lines.append(_("{number}. {word} (found {count} times)").format(number=number, word=issue.word, count=issue.count))
			if issue.kind == spellCheck.KIND_JUNK:
				# Translators: Report note for a stray symbol or a mark without a consonant.
				lines.append("\t" + _("Stray symbol or mark"))
			elif issue.kind == spellCheck.KIND_RARE and issue.note:
				# Translators: Report note for a word the dictionary knows but the document spells otherwise far more often.
				lines.append("\t" + _("Rare spelling: the document uses {word} {count} times.").format(word=issue.note[0], count=issue.note[1]))
			if issue.kind == spellCheck.KIND_UNKNOWN and issue.suggestions:
				# Only the suggestions already found when the word was selected; searching all of them takes minutes.
				# Translators: Report line with the spellings that were offered for the word in the window.
				lines.append("\t" + _("Suggestions: {list}").format(list=", ".join(issue.suggestions)))
			for index, _start, _end in issue.places:
				page = document.pageOf(index)
				if page:
					# Translators: Place of a word in the saved report.
					place = _("Page {page}, line {line}").format(page=page, line=index + 1)
				else:
					# Translators: Place of a word in the saved report when the document has no page numbers.
					place = _("Line {line}").format(line=index + 1)
				lines.append("\t%s: %s" % (place, document.paragraphs[index]))
			lines.append("")
		return lines

	def _saveReport(self):
		"""Writes what the window already holds (words, counts, places, sentences); nothing is searched, so it is instant."""
		if not self._issues:
			# Translators: Spoken when the report is asked for but no spelling error is listed.
			ui.message(_("No spelling errors to save"))
			return
		path = self._reportPath()
		temporary = path + ".part"
		try:
			lines = self._reportLines(self._issues, self._document)
			with open(temporary, "w", encoding="utf-8-sig", newline="") as reportFile:
				reportFile.write("\r\n".join(lines))
			os.replace(temporary, path)
		except OSError:
			# Translators: Spoken when the spelling error report could not be written.
			ui.message(_("The report could not be saved."))
			return
		self._confirm()
		# Translators: Spoken after the spelling error report was saved. {name} is the report file name.
		ui.message(_("Report saved as {name}").format(name=os.path.basename(path)))

	# ----------------------------------------------------------------------------------------------- menu and keys

	def _actions(self):
		"""(id, label, shortcut key, handler) of every action; the context menu, the Actions button and the keys use this one list."""
		return (
			(self._ids["edit"], _("Edit..."), "E", self._edit),
			(self._ids["ignore"], _("Ignore"), "I", self._ignore),
			(self._ids["remove"], _("Remove from the document"), "D", self._remove),
			(self._ids["add"], _("Add to the dictionary"), "A", self._addToDictionary),
			(
				self._ids["frequent"],
				_("Add words found {count} times or more to the dictionary").format(count=_FREQUENT_WORD),
				"W",
				self._addFrequent,
			),
		)

	def _bindShortcuts(self):
		"""Alt+letter runs an action from anywhere in the window, so a list needs no context menu. The letters are shown in the menu."""
		self._idRefs = {name: wx.NewIdRef() for name in ("edit", "ignore", "remove", "add", "frequent")}
		self._ids = {name: int(ref) for name, ref in self._idRefs.items()}
		entries = []
		for itemId, _label, key, handler in self._actions():
			entries.append(wx.AcceleratorEntry(wx.ACCEL_ALT, ord(key), itemId))
			self.Bind(wx.EVT_MENU, lambda evt, handler=handler: handler(), id=itemId)
		self.SetAcceleratorTable(wx.AcceleratorTable(entries))

	def _makeMenu(self):
		menu = wx.Menu()
		# Translators: Items of the menu of the spelling error window. The letter after Alt+ runs the item from the lists.
		for itemId, label, key, _handler in self._actions():
			menu.Append(itemId, "%s\tAlt+%s" % (label, key))
		return menu

	def _showMenu(self, position=None):
		menu = self._makeMenu()
		if position is None:
			self.PopupMenu(menu)
		else:
			self.PopupMenu(menu, position)
		menu.Destroy()

	def _onMenuRequested(self, evt):
		self._showMenu()

	def _onActionsButton(self, evt):
		self._showMenu(self.actionsButton.GetPosition())

	def _inLists(self):
		return self.FindFocus() in (self.wordList, self.suggestionList)

	def _onCharHook(self, evt):
		key = evt.GetKeyCode()
		if key == wx.WXK_ESCAPE:
			self.EndModal(wx.ID_CANCEL)
			return
		if key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and (self._inLists() or self.FindFocus() is self.editBox):
			self._accept()
			return
		if self._inLists() and (key == wx.WXK_WINDOWS_MENU or (key == wx.WXK_F10 and evt.ShiftDown())):
			self._showMenu()
			return
		evt.Skip()

	def _onClose(self, evt):
		self.EndModal(wx.ID_OK)

	def showAndFocus(self):
		self.wordList.SetFocus()
		return self.ShowModal()
