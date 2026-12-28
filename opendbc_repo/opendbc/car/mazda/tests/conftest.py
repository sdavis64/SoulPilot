"""
Copyright (c) 2026-, Zeph Leggett.

This file is part of zoompilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

From ZoomPilot by Zeph Leggett: V6's freeze (EPS_V6_FREEZE=1). A V6 test that is skipped has shown nothing, so it counts as
failed. Which tests are V6's is told by their names.
"""
import os
import re

import pytest

FREEZE = os.environ.get("EPS_V6_FREEZE") == "1"


def fail_a_skipped_v6_test(report) -> None:
  if FREEZE and report.skipped and re.search(r"v6|d11", report.nodeid, re.I):
    why = report.longrepr[2] if isinstance(report.longrepr, tuple) else str(report.longrepr)
    report.outcome, report.longrepr = "failed", f"at the freeze no V6 test may be skipped: {why}"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
  fail_a_skipped_v6_test((yield).get_result())


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
  fail_a_skipped_v6_test((yield).get_result())
