# A part of NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 NV Access Limited
# This file may be used under the terms of the GNU General Public License, version 2 or later.
# For more details see: https://www.gnu.org/licenses/gpl-2.0.html
*** Settings ***
Documentation	Experimental: the steps from #20822, switching from the terminal with the task switcher
Force Tags	NVDA	smoke test	issueRepro

# for start & quit in Test Setup and Test Test Teardown
Library	NvdaLib.py
# for test cases
Library	issueReproTests.py
Library	ScreenCapLibrary

Test Setup	default setup
Test Teardown	default teardown

*** Keywords ***
default teardown
	logForegroundWindowTitle
	${screenshotName}=	create_preserved_test_output_filename	failedTest.png
	Run Keyword If Test Failed	Take Screenshot	${screenShotName}
	dump_speech_to_log
	close_test_windows
	quit NVDA

default setup
	logForegroundWindowTitle
	start NVDA	standard-dontShowWelcomeDialog.ini
	logForegroundWindowTitle
	enable_verbose_debug_logging_if_requested

*** Test Cases ***
altTabFromTerminal
	[Documentation]	Hold alt and press tab until the task switcher reaches the app, as in #20822.
	test_altTabFromTerminal
winTabFromTerminal
	[Documentation]	Open task view with windows+tab and arrow to the app, as in #20822.
	test_winTabFromTerminal
