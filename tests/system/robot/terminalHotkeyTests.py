# A part of NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 NV Access Limited
# This file may be used under the terms of the GNU General Public License, version 2 or later.
# For more details see: https://www.gnu.org/licenses/gpl-2.0.html

"""Experimental: the #20822 scenario with only built-in Windows apps.
A Windows Terminal quake window is shown and hidden with its global hotkey (windows+backquote).
Hiding it makes Windows pick the next window, Notepad, with no task switcher involved.
Without a fix, NVDA can stay silent and NVDA+t keeps reporting the hidden Terminal.
"""

# imported methods start with underscore (_) so they don't get imported into robot files as keywords
import os as _os
import re as _re
import tempfile as _tempfile

import NvdaLib as _NvdaLib
from robot.libraries.BuiltIn import BuiltIn as _BuiltIn
from robot.libraries.Process import Process as _ProcessLib
from SystemTestSpy import _blockUntilConditionMet, _getLib
from SystemTestSpy.windows import CloseWindow as _closeWindow
from SystemTestSpy.windows import GetForegroundHwnd as _getForegroundHwnd
from SystemTestSpy.windows import GetForegroundWindowTitle as _getForegroundWindowTitle
from SystemTestSpy.windows import GetVisibleWindowTitles as _getVisibleWindowTitles
from SystemTestSpy.windows import GetWindowWithTitle as _getWindowWithTitle
from SystemTestSpy.windows import sendKeyboardEvent as _sendKeyboardEvent

_builtIn = _BuiltIn()
_process: _ProcessLib = _getLib("Process")
# Registers WindowsLib keywords such as logForegroundWindowTitle, used by the robot setup and teardown.
_getLib("WindowsLib")

_VK_LWIN = 0x5B
_VK_OEM_3 = 0xC0
"""The backquote key on a US keyboard. Terminal binds its hotkey to the key's scan code, 41."""
_SC_BACKQUOTE = 41
_KEYUP = 0x2
_NOTEPAD_MARKER = "terminalHotkeyNotepad"
_TERMINAL_MARKER = "terminalHotkeyQuake"
_ROUNDS = 8
_windows = []


def _spoken(text: str) -> str:
	"""Text reduced to lowercase letters and digits.
	The speech spy keeps speech as the synth gets it, so "fooBar.txt" is "foo Bar dot txt" there.
	"""
	return _re.sub(r"[^a-z0-9]", "", text.lower())


def _waitForSpoken(marker: str, startIndex: int, maxWaitSeconds: float) -> bool:
	"""Wait until NVDA says marker, in speech from startIndex on."""
	spy = _NvdaLib.getSpyLib()
	success, _ = _blockUntilConditionMet(
		getValue=lambda: spy.get_speech_at_index_until_now(startIndex),
		giveUpAfterSeconds=maxWaitSeconds,
		shouldStopEvaluator=lambda speech: _spoken(marker) in _spoken(speech),
		intervalBetweenSeconds=0.1,
		errorMessage=None,
	)
	return success


def _pressTerminalHotkey() -> None:
	_sendKeyboardEvent(_VK_LWIN, 0, 0, 0)
	_sendKeyboardEvent(_VK_OEM_3, _SC_BACKQUOTE, 0, 0)
	_sendKeyboardEvent(_VK_OEM_3, _SC_BACKQUOTE, _KEYUP, 0)
	_sendKeyboardEvent(_VK_LWIN, 0, _KEYUP, 0)


def _startAndFindWindow(command: str, marker: str):
	_process.start_process(command, shell=True)
	success, window = _blockUntilConditionMet(
		getValue=lambda: _getWindowWithTitle(_re.compile(marker), lambda m: _builtIn.log(m, "DEBUG")),
		giveUpAfterSeconds=20,
		shouldStopEvaluator=lambda w: w is not None,
		intervalBetweenSeconds=0.5,
		errorMessage=None,
	)
	if not success:
		_builtIn.fatal_error(f"No window for {marker}. Visible windows: {_getVisibleWindowTitles()}")
	_windows.append(window)
	return window


def _waitForForeground(hwnd: int) -> bool:
	success, _ = _blockUntilConditionMet(
		getValue=_getForegroundHwnd,
		giveUpAfterSeconds=5,
		shouldStopEvaluator=lambda h: h == hwnd,
		errorMessage=None,
	)
	return success


def test_hideTerminalWithHotkey() -> None:
	spy = _NvdaLib.getSpyLib()
	folder = _tempfile.mkdtemp()
	notepadFile = _os.path.join(folder, f"{_NOTEPAD_MARKER}.txt")
	with open(notepadFile, "w", encoding="UTF-8") as f:
		f.write("Plain text body\n")
	notepad = _startAndFindWindow(f'start notepad "{notepadFile}"', _NOTEPAD_MARKER)
	# The window named _quake is Terminal's quake window, which windows+backquote shows and hides.
	terminal = _startAndFindWindow(
		f"start wt -w _quake new-tab --title {_TERMINAL_MARKER} --suppressApplicationTitle cmd /k",
		_TERMINAL_MARKER,
	)
	if not _waitForForeground(terminal.hwndVal):
		raise AssertionError(
			f"Terminal didn't come to the front, foreground is {_getForegroundWindowTitle()!r}",
		)
	spy.wait_for_speech_to_finish()
	failures = []
	results = []
	for round in range(_ROUNDS):
		if round > 0:
			# Show Terminal again, from Notepad.
			_pressTerminalHotkey()
			if not _waitForForeground(terminal.hwndVal):
				raise AssertionError(
					f"Round {round}: the hotkey didn't show Terminal, foreground is {_getForegroundWindowTitle()!r}",
				)
			spy.wait_for_speech_to_finish()
		hideIndex = spy.get_next_speech_index()
		_pressTerminalHotkey()
		switched = _waitForForeground(notepad.hwndVal)
		foreground = _getForegroundWindowTitle()
		announced = _waitForSpoken(_NOTEPAD_MARKER, hideIndex, maxWaitSeconds=5)
		spy.wait_for_speech_to_finish()
		speech = spy.get_speech_at_index_until_now(hideIndex)
		titleIndex = spy.get_next_speech_index()
		spy.emulateKeyPress("NVDA+t")
		spy.wait_for_speech_to_finish()
		titleSpeech = spy.get_speech_at_index_until_now(titleIndex)
		result = (
			f"Round {round}: foreground {foreground!r}, announced {announced},"
			f" NVDA+t said {titleSpeech!r}, speech {speech!r}"
		)
		results.append(result)
		_builtIn.log(result, level="WARN")
		if not switched:
			raise AssertionError(f"Hiding Terminal didn't bring Notepad forward. {result}")
		if not (announced and _spoken(_NOTEPAD_MARKER) in _spoken(titleSpeech)):
			failures.append(result)
	_builtIn.log(
		f"terminalHotkey tally: {len(results) - len(failures)} of {len(results)} switches OK",
		level="WARN",
	)
	if failures:
		raise AssertionError("NVDA was left behind:\n" + "\n".join(failures))


def close_test_windows() -> None:
	while _windows:
		_closeWindow(_windows.pop())
