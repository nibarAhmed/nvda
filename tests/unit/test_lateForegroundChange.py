# A part of NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 NV Access Limited, nibarAhmed
# This file may be used under the terms of the GNU General Public License, version 2 or later, as modified by the NVDA license.
# For full terms and any additional permissions, see the NVDA license file: https://github.com/nvaccess/nvda/blob/master/copying.txt

"""Tests for recovering focus when GetForegroundWindow reports a new foreground window late (#20822)."""

import unittest
from unittest.mock import patch

import eventHandler
import IAccessibleHandler
import NVDAObjects
import NVDAObjects.window
import winUser

OLD_WINDOW = 100
NEW_WINDOW = 200


class TestRecoverFocusDroppedForLateForeground(unittest.TestCase):
	def setUp(self) -> None:
		self.foreground = OLD_WINDOW
		self.now = 1000.0
		self.focus = self._windowObject(OLD_WINDOW)
		self.realFocus = object()
		patches = [
			patch.object(winUser, "getForegroundWindow", lambda: self.foreground),
			patch.object(winUser, "getAncestor", lambda hwnd, flags: hwnd),
			patch.object(winUser, "getClassName", lambda hwnd: "cls"),
			patch.object(winUser, "isDescendantWindow", lambda parent, child: parent == child),
			patch.object(IAccessibleHandler.time, "monotonic", lambda: self.now),
			patch.object(IAccessibleHandler.core, "requestPump"),
			patch.object(NVDAObjects.NVDAObject, "objectWithFocus", lambda: self.realFocus),
			patch.object(eventHandler, "queueEvent"),
			patch.object(IAccessibleHandler, "_settlingForeground", 0),
			patch.object(IAccessibleHandler, "_settlingForegroundSince", 0.0),
		]
		for p in patches:
			p.start()
			self.addCleanup(p.stop)
		self.requestPump = IAccessibleHandler.core.requestPump
		self.queueEvent = eventHandler.queueEvent
		focusPatch = patch.object(eventHandler, "lastQueuedFocusObject", self.focus)
		focusPatch.start()
		self.addCleanup(focusPatch.stop)
		IAccessibleHandler._droppedFocusWindows.clear()
		self.addCleanup(IAccessibleHandler._droppedFocusWindows.clear)

	@staticmethod
	def _windowObject(windowHandle: int) -> NVDAObjects.window.Window:
		obj = object.__new__(NVDAObjects.window.Window)
		obj.windowHandle = windowHandle
		return obj

	def _pump(self, seconds: float = 0.0) -> None:
		self.now += seconds
		IAccessibleHandler._recoverFocusDroppedForLateForeground()

	def _settle(self) -> None:
		"""Pump until the foreground has stayed the same long enough to be trusted."""
		self._pump()
		self._pump(IAccessibleHandler.FOREGROUND_SETTLE_TIME + 0.01)

	def test_doesNothingWithoutDroppedEvents(self) -> None:
		self.foreground = NEW_WINDOW
		self._settle()
		self.requestPump.assert_not_called()
		self.queueEvent.assert_not_called()

	def test_movesFocusWhenForegroundCatchesUp(self) -> None:
		IAccessibleHandler._noteDroppedFocusWinEvent(NEW_WINDOW)
		self._settle()
		# Still waiting for the foreground to change, so keep pumping.
		self.requestPump.assert_called()
		self.queueEvent.assert_not_called()
		self.foreground = NEW_WINDOW
		self._settle()
		self.queueEvent.assert_called_once_with("gainFocus", self.realFocus)
		# Only recovered once.
		self.requestPump.reset_mock()
		self._settle()
		self.requestPump.assert_not_called()
		self.queueEvent.assert_called_once()

	def test_waitsForForegroundToSettle(self) -> None:
		IAccessibleHandler._noteDroppedFocusWinEvent(NEW_WINDOW)
		self.foreground = NEW_WINDOW
		self._pump()
		self.queueEvent.assert_not_called()
		self._pump(IAccessibleHandler.FOREGROUND_SETTLE_TIME + 0.01)
		self.queueEvent.assert_called_once_with("gainFocus", self.realFocus)

	def test_keepsFocusAlreadyInForegroundWindow(self) -> None:
		IAccessibleHandler._noteDroppedFocusWinEvent(NEW_WINDOW)
		self.foreground = NEW_WINDOW
		with patch.object(eventHandler, "lastQueuedFocusObject", self._windowObject(NEW_WINDOW)):
			self._settle()
		self.queueEvent.assert_not_called()

	def test_ignoresForegroundWithoutDroppedEvents(self) -> None:
		"""Such as a context menu's owner, while focus is on the menu."""
		IAccessibleHandler._noteDroppedFocusWinEvent(NEW_WINDOW)
		self.foreground = 300
		self._settle()
		self.queueEvent.assert_not_called()

	def test_waitsForForegroundToSettleWhenWatchingAgain(self) -> None:
		IAccessibleHandler._noteDroppedFocusWinEvent(NEW_WINDOW)
		self.foreground = NEW_WINDOW
		self._settle()
		self.queueEvent.reset_mock()
		self._pump(1.0)
		# NEW_WINDOW becomes the foreground again during a later switch.
		IAccessibleHandler._noteDroppedFocusWinEvent(NEW_WINDOW)
		self._pump()
		self.queueEvent.assert_not_called()

	def test_ignoresDestroyedWindow(self) -> None:
		with patch.object(winUser, "getAncestor", lambda hwnd, flags: 0):
			IAccessibleHandler._noteDroppedFocusWinEvent(NEW_WINDOW)
		self.assertEqual(IAccessibleHandler._droppedFocusWindows, set())

	def test_stopsWatchingAfterTimeout(self) -> None:
		IAccessibleHandler._noteDroppedFocusWinEvent(NEW_WINDOW)
		self._pump(IAccessibleHandler.LATE_FOREGROUND_TIMEOUT + 0.1)
		self.foreground = NEW_WINDOW
		self.requestPump.reset_mock()
		self._settle()
		self.requestPump.assert_not_called()
		self.queueEvent.assert_not_called()


class TestDroppedFocusWinEvents(unittest.TestCase):
	def setUp(self) -> None:
		IAccessibleHandler._droppedFocusWindows.clear()
		self.addCleanup(IAccessibleHandler._droppedFocusWindows.clear)

	def test_foregroundWinEventForBackgroundWindowIsNoted(self) -> None:
		with (
			patch.object(winUser, "getForegroundWindow", lambda: OLD_WINDOW),
			patch.object(winUser, "getAncestor", lambda hwnd, flags: hwnd),
		):
			self.assertFalse(
				IAccessibleHandler.processForegroundWinEvent(NEW_WINDOW, winUser.OBJID_CLIENT, 0),
			)
		self.assertEqual(IAccessibleHandler._droppedFocusWindows, {NEW_WINDOW})
