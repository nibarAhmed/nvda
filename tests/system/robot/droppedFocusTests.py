# A part of NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 NV Access Limited
# This file may be used under the terms of the GNU General Public License, version 2 or later.
# For more details see: https://www.gnu.org/licenses/gpl-2.0.html

"""Tests that NVDA follows a window switch even when it drops the focus events for it (#20822).
Windows can report a focus or foreground change late, so NVDA drops the focus events that come with it.
These tests make that happen on purpose, so they don't depend on the timing of a particular Windows version.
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

_builtIn = _BuiltIn()
_process: _ProcessLib = _getLib("Process")
# Registers WindowsLib keywords such as logForegroundWindowTitle, used by the robot setup and teardown.
_getLib("WindowsLib")

_MARKERS = ("droppedFocusFirst", "droppedFocusSecond")
_SWITCHES = 6
#: Long enough to drop every focus event of a switch, short enough for NVDA to still be watching afterwards.
_DROP_SECONDS = 0.7
_windows = []


def _startNotepad(folder: str, marker: str) -> None:
	path = _os.path.join(folder, f"{marker}.txt")
	with open(path, "w", encoding="UTF-8") as f:
		f.write("Plain text body\n")
	_process.start_process(f'start notepad "{path}"', shell=True)
	success, window = _blockUntilConditionMet(
		getValue=lambda: _getWindowWithTitle(_re.compile(marker), lambda m: _builtIn.log(m, "DEBUG")),
		giveUpAfterSeconds=10,
		shouldStopEvaluator=lambda w: w is not None,
		intervalBetweenSeconds=0.5,
		errorMessage=None,
	)
	if not success:
		_builtIn.fatal_error(f"No window for {marker}. Visible windows: {_getVisibleWindowTitles()}")
	_windows.append(window)


def test_switchWithDroppedFocusEvents() -> None:
	spy = _NvdaLib.getSpyLib()
	folder = _tempfile.mkdtemp()
	for marker in _MARKERS:
		_startNotepad(folder, marker)
	spy.wait_for_speech_to_finish()
	silent = []
	for attempt in range(_SWITCHES):
		before = _getForegroundHwnd()
		startIndex = spy.get_next_speech_index()
		spy.drop_focus_events(_DROP_SECONDS)
		spy.emulateKeyPress("alt+tab")
		_blockUntilConditionMet(
			getValue=_getForegroundHwnd,
			giveUpAfterSeconds=3,
			shouldStopEvaluator=lambda hwnd, before=before: hwnd and hwnd != before,
			intervalBetweenSeconds=0.1,
			errorMessage=None,
		)
		title = _getForegroundWindowTitle()
		marker = next((m for m in _MARKERS if m in title), None)
		if marker is None:
			raise AssertionError(f"Switch {attempt} went to {title!r} rather than the other Notepad window")
		if spy.wait_for_specific_speech_no_raise(marker, afterIndex=startIndex - 1, maxWaitSeconds=5) is None:
			silent.append(attempt)
			_builtIn.log(
				f"Switch {attempt}: silent on {title!r}."
				f" Speech since switch: {spy.get_speech_at_index_until_now(startIndex)!r}",
				level="WARN",
			)
		spy.wait_for_speech_to_finish()
	_builtIn.log(
		f"droppedFocus tally: {_SWITCHES - len(silent)} of {_SWITCHES} switches announced",
		level="WARN",
	)
	if silent:
		raise AssertionError(f"NVDA stayed silent after switches {silent} of {_SWITCHES}")


def close_test_windows() -> None:
	while _windows:
		_closeWindow(_windows.pop())
