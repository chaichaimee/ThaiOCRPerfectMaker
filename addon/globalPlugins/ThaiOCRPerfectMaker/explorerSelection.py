# explorerSelection.py

import os

import comtypes
import comtypes.client
import logHandler


def _pathOf(folderItem):
	try:
		return str(folderItem.Path)
	except (comtypes.COMError, AttributeError, ValueError):
		return ""


def _selectedFileOfTab(document):
	"""Return the path of the focused item of an Explorer tab, or of its only selected item."""
	selection = document.SelectedItems()
	count = int(selection.Count)
	if count == 0:
		return ""
	if count == 1:
		return _pathOf(selection.Item(0))
	return _pathOf(document.FocusedItem)


def getSelectedFile(explorerHwnd):
	"""Path of the file or folder selected in the Explorer window with this handle, or an empty string.

	Runs COM calls, so it must be called from a worker thread. Tabs of one Windows 11 Explorer window share
	the window handle; the first tab that reports a selected file wins.
	"""
	comtypes.CoInitialize()
	try:
		shell = comtypes.client.CreateObject("Shell.Application", dynamic=True)
		windows = shell.Windows()
		for index in range(int(windows.Count)):
			try:
				window = windows.Item(index)
				if window is None or int(window.HWND) != explorerHwnd:
					continue
				path = _selectedFileOfTab(window.Document)
			except (comtypes.COMError, AttributeError, ValueError, TypeError):
				logHandler.log.debugWarning("ThaiOCRPerfectMaker: could not read an Explorer tab", exc_info=True)
				continue
			if path and os.path.exists(path):
				return path
	except (comtypes.COMError, OSError):
		logHandler.log.debugWarning("ThaiOCRPerfectMaker: Shell.Application is not available", exc_info=True)
	finally:
		comtypes.CoUninitialize()
	return ""
