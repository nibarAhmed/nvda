# A part of NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 NV Access Limited
# This file may be used under the terms of the GNU General Public License, version 2 or later.
# For more details see: https://www.gnu.org/licenses/gpl-2.0.html

"""Experimental: the steps to reproduce #20822 with vanilla apps.
Start in the terminal, then use the task switcher (alt+tab held, or windows+tab) to move to Notepad or Edge.
Without a fix, NVDA can stay silent and NVDA+t keeps reporting the old window.
Keys are sent as real keyboard input, and NVDA's speech tells us when the switcher reached the app.
"""

# imported methods start with underscore (_) so they don't get imported into robot files as keywords
import os as _os
import re as _re
import tempfile as _tempfile
import time as _time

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

_VK_TAB = 0x09
_VK_RETURN = 0x0D
_VK_MENU = 0x12
_VK_ESCAPE = 0x1B
_VK_RIGHT = 0x27
_VK_LWIN = 0x5B
_KEYUP = 0x2
_NOTEPAD_MARKER = "issueReproNotepad"
_EDGE_MARKER = "issueReproEdge"
_ROUNDS = 3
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


def _press(vk: int) -> None:
	_sendKeyboardEvent(vk, 0, 0, 0)
	_sendKeyboardEvent(vk, 0, _KEYUP, 0)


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


def _startApps():
	"""@return: the terminal window the tests start from, then the Notepad and Edge windows."""
	terminal = (_getForegroundHwnd(), _getForegroundWindowTitle())
	_builtIn.log(f"Terminal: {terminal}", level="WARN")
	folder = _tempfile.mkdtemp()
	notepadFile = _os.path.join(folder, f"{_NOTEPAD_MARKER}.txt")
	with open(notepadFile, "w", encoding="UTF-8") as f:
		f.write("Plain text body\n")
	edgeFile = _os.path.join(folder, "page.html")
	with open(edgeFile, "w", encoding="UTF-8") as f:
		f.write(f"<html><head><title>{_EDGE_MARKER}</title></head><body><p>Web body</p></body></html>")
	notepad = _startAndFindWindow(f'start notepad "{notepadFile}"', _NOTEPAD_MARKER)
	edge = _startAndFindWindow(
		"start msedge"
		" --no-first-run --no-default-browser-check --force-renderer-accessibility"
		" --disable-notifications --disable-session-crashed-bubble --lang=en-US --new-window"
		f' --user-data-dir="{_os.path.join(folder, "edgeProfile")}"'
		f' "{edgeFile}"',
		_EDGE_MARKER,
	)
	_NvdaLib.getSpyLib().wait_for_speech_to_finish()
	return terminal, notepad, edge


def _switchWithTaskSwitcher(useTaskView: bool, marker: str) -> int | None:
	"""Move through the task switcher until NVDA speaks marker, then pick that item.
	@return: the speech index when the item was picked, or None if the switcher never reached it.
	"""
	spy = _NvdaLib.getSpyLib()
	if useTaskView:
		_sendKeyboardEvent(_VK_LWIN, 0, 0, 0)
		_press(_VK_TAB)
		_sendKeyboardEvent(_VK_LWIN, 0, _KEYUP, 0)
		_time.sleep(1)
		nextKey = _VK_RIGHT
	else:
		_sendKeyboardEvent(_VK_MENU, 0, 0, 0)
		nextKey = _VK_TAB
	reached = False
	for _ in range(8):
		index = spy.get_next_speech_index()
		_press(nextKey)
		if _waitForSpoken(marker, index, maxWaitSeconds=1.5):
			reached = True
			break
	pickIndex = spy.get_next_speech_index()
	if useTaskView:
		_press(_VK_RETURN if reached else _VK_ESCAPE)
	else:
		if not reached:
			_press(_VK_ESCAPE)
		_sendKeyboardEvent(_VK_MENU, 0, _KEYUP, 0)
	return pickIndex if reached else None


def _runRounds(useTaskView: bool) -> None:
	spy = _NvdaLib.getSpyLib()
	(terminalHwnd, terminalTitle), notepad, edge = _startApps()
	failures = []
	results = []
	for round in range(_ROUNDS):
		for target in (notepad, edge):
			marker = _NOTEPAD_MARKER if target is notepad else _EDGE_MARKER
			if _getForegroundHwnd() != terminalHwnd:
				# Alt+tab with more tabs each time goes further back, until it reaches the terminal.
				for tabs in range(1, 5):
					_sendKeyboardEvent(_VK_MENU, 0, 0, 0)
					for _ in range(tabs):
						_press(_VK_TAB)
					_sendKeyboardEvent(_VK_MENU, 0, _KEYUP, 0)
					back, _ = _blockUntilConditionMet(
						getValue=_getForegroundHwnd,
						giveUpAfterSeconds=2,
						shouldStopEvaluator=lambda hwnd: hwnd == terminalHwnd,
						errorMessage=None,
					)
					if back:
						break
				if not back:
					raise AssertionError(
						f"Couldn't get back to the terminal {terminalTitle!r}, foreground is {_getForegroundWindowTitle()!r}",
					)
				spy.wait_for_speech_to_finish()
			pickIndex = _switchWithTaskSwitcher(useTaskView, marker)
			if pickIndex is None:
				raise AssertionError(f"The task switcher never reached {marker}")
			switched, _ = _blockUntilConditionMet(
				getValue=_getForegroundHwnd,
				giveUpAfterSeconds=3,
				shouldStopEvaluator=lambda hwnd, target=target: hwnd == target.hwndVal,
				errorMessage=None,
			)
			# Only speech after picking the item counts, as NVDA already spoke the marker in the switcher.
			announced = _waitForSpoken(marker, pickIndex, maxWaitSeconds=5)
			spy.wait_for_speech_to_finish()
			titleIndex = spy.get_next_speech_index()
			spy.emulateKeyPress("NVDA+t")
			spy.wait_for_speech_to_finish()
			titleSpeech = spy.get_speech_at_index_until_now(titleIndex)
			ok = switched and announced and _spoken(marker) in _spoken(titleSpeech)
			result = (
				f"Round {round} to {marker}: switched {switched}, announced {announced},"
				f" NVDA+t said {titleSpeech!r}"
			)
			results.append(result)
			_builtIn.log(result, level="WARN")
			if not ok:
				failures.append(result)
	_builtIn.log(
		f"issueRepro tally: {len(results) - len(failures)} of {len(results)} switches OK",
		level="WARN",
	)
	if failures:
		raise AssertionError("NVDA was left behind:\n" + "\n".join(failures))


def test_altTabFromTerminal() -> None:
	_runRounds(useTaskView=False)


def test_winTabFromTerminal() -> None:
	_runRounds(useTaskView=True)


def close_test_windows() -> None:
	while _windows:
		_closeWindow(_windows.pop())
