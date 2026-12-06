"""The platform fact: POSIX stops a program and its helpers through one process group, and Windows has none.

A render section's program is often a launcher such as `npx remotion`, whose work is done by the
processes under it. `run_program` starts the program as the leader of its own group and kills the
group when the run stops, which only a real process tree on this machine can prove. Windows has no
group to signal, so the launcher alone is killed there and this file has nothing to assert.

The policy half is `tests/decktalk/pictures/test_command.py`, which holds that a stopped run returns
quickly on every platform.
"""

from __future__ import annotations

import os
import signal
import sys
import time
from pathlib import Path

import pytest

from decktalk.errors import ToolError
from decktalk.media.environment import children_see
from decktalk.pictures import command

pytestmark = pytest.mark.platform
"""Every test here is about this machine, so only the group that names this platform runs one."""


WINDOWS = os.name == "nt"
"""Whether this is the platform with no process group to stop a helper through."""

HELPED = """
import pathlib, subprocess, sys, time
helper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
pathlib.Path(sys.argv[1]).write_text(str(helper.pid))
time.sleep(30)
"""


def test_a_stopped_program_takes_the_helpers_it_started_with_it(tmp_path: Path) -> None:
    """A helper left running goes on writing a video nobody waits for and holds the machine."""
    if WINDOWS:
        pytest.skip("Windows has no process group to stop a helper through")
    named = tmp_path / "helper.pid"

    def halted() -> None:
        if named.exists() and named.read_text():
            raise ToolError("another section failed")

    program = (sys.executable, "-c", HELPED, str(named))
    with children_see(os.environ), pytest.raises(ToolError, match="another section failed"):
        command.run_program(
            program, root=tmp_path, out=tmp_path / "out.mp4", words={}, timeout=30.0, what="section 3", check=halted
        )
    helper = int(named.read_text())
    try:
        assert gone(helper)
    finally:
        if not gone(helper, within=0.0):
            os.kill(helper, signal.SIGKILL)


def gone(pid: int, within: float = 5.0) -> bool:
    """Whether a process that is no child of this one has ended, asked until it has or the wait runs out."""
    deadline = time.monotonic() + within
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)
