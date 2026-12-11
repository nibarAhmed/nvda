# A part of NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 NV Access Limited
# This file may be used under the terms of the GNU General Public License, version 2 or later.
# For more details see: https://www.gnu.org/licenses/gpl-2.0.html

"""Experimental: switch between vanilla Windows apps with alt+tab and check NVDA announces each switch.
See #20822, where NVDA could stay silent on the old window after a switch.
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

_NOTEPAD_MARKER = "focusSwitchNotepad"
_EDGE_MARKER = "focusSwitchEdge"
_SWITCHES = 12
_ANNOUNCE_TIMEOUT = 4.0
_windows = []


def _log(message: str) -> None:
	_builtIn.log(message, level="WARN")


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


def _startApps() -> None:
	folder = _tempfile.mkdtemp()
	notepadFile = _os.path.join(folder, f"{_NOTEPAD_MARKER}.txt")
	with open(notepadFile, "w", encoding="UTF-8") as f:
		f.write("Plain text body\n")
	edgeFile = _os.path.join(folder, "page.html")
	with open(edgeFile, "w", encoding="UTF-8") as f:
		f.write(f"<html><head><title>{_EDGE_MARKER}</title></head><body><p>Web body</p></body></html>")
	_startAndFindWindow(f'start notepad "{notepadFile}"', _NOTEPAD_MARKER)
	_startAndFindWindow(
		"start msedge"
		" --no-first-run --no-default-browser-check --force-renderer-accessibility"
		" --disable-notifications --disable-session-crashed-bubble --lang=en-US --new-window"
		f' --user-data-dir="{_os.path.join(folder, "edgeProfile")}"'
		f' "{edgeFile}"',
		_EDGE_MARKER,
	)
	_NvdaLib.getSpyLib().wait_for_speech_to_finish()


def _markerFor(title: str) -> str | None:
	for marker in (_NOTEPAD_MARKER, _EDGE_MARKER):
		if marker in title:
			return marker
	return None


def test_altTabBetweenNotepadAndEdge() -> None:
	spy = _NvdaLib.getSpyLib()
	_startApps()
	announced = []
	silent = []
	noSwitch = 0
	for attempt in range(_SWITCHES):
		before = _getForegroundHwnd()
		startIndex = spy.get_next_speech_index()
		spy.emulateKeyPress("alt+tab")
		switched, _ = _blockUntilConditionMet(
			getValue=_getForegroundHwnd,
			giveUpAfterSeconds=3,
			shouldStopEvaluator=lambda hwnd, before=before: hwnd != before,
			intervalBetweenSeconds=0.1,
			errorMessage=None,
		)
		title = _getForegroundWindowTitle()
		marker = _markerFor(title)
		if not switched or marker is None:
			noSwitch += 1
			_log(f"Switch {attempt}: foreground did not move to a test window (now {title!r})")
			continue
		index = spy.wait_for_specific_speech_no_raise(
			marker,
			afterIndex=startIndex - 1,
			maxWaitSeconds=_ANNOUNCE_TIMEOUT,
		)
		if index is None:
			silent.append(title)
			_log(
				f"Switch {attempt}: SILENT on {title!r}."
				f" Speech since switch: {spy.get_speech_at_index_until_now(startIndex)!r}",
			)
		else:
			announced.append(title)
		spy.wait_for_speech_to_finish()
	_log(
		f"focusSwitch tally: {len(announced)} announced, {len(silent)} silent,"
		f" {noSwitch} did not switch, out of {_SWITCHES}",
	)
	if silent or noSwitch:
		raise AssertionError(
			f"{len(silent)} silent and {noSwitch} missed switches out of {_SWITCHES}. Silent on: {silent}",
		)


def close_test_windows() -> None:
	while _windows:
		_closeWindow(_windows.pop())
