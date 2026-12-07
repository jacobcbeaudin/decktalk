"""The command renderer: a section whose picture a program draws, handed its motion document.

A page section's picture is the page, stepped one frame at a time. A render section is narrated
exactly as a page section is, so the take decides its length, `cue` resolves its cues from its words
and the narration runs through it without a pause. What draws its picture is a program instead: this
writes the section's motion document, which is the frame rate, the size, the length, every spoken
word and every cue's second, and runs the program once to write the video. Remotion, a three.js page
under a frame stepper of its own, or a script that composes an ffmpeg filter graph all fit, because
the contract is one JSON file in and one video out.

A program may also write the landings of what it drew, in the shape a page reports its lanes, and
verify then masks and measures them as it does a page's. Without them verify cannot measure the
section's cues, and it says so on the stream rather than passing them.

The words a program is given are replaced before it runs:

    {motion}    the motion document it reads
    {out}       the video it writes
    {landings}  where it may write its landings
    {python}    the Python this run is
    {ffmpeg}    the ffmpeg this run encodes with

`run_program` runs the program, in a scratch folder and with a scrubbed environment.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from decktalk.errors import ToolError
from decktalk.inputs.programs import project_files
from decktalk.media import ffmpeg
from decktalk.media.environment import program_environment
from decktalk.media.pagereport import MotionLane
from decktalk.results import Word
from decktalk.toolchain import tail, traced

log = logging.getLogger(__name__)

MOTION_FILE = "motion.json"
"""What the motion document is called in a section's own render directory."""

LANDINGS_FILE = "landings.json"
"""Where a command may write the landings of what it drew, in the same directory."""

LANES = TypeAdapter(tuple[MotionLane, ...])
"""The landings file read as a page's lanes are, so verify reads one shape whoever drew the picture."""


@dataclass(frozen=True)
class Rendered:
    """What one run of a section's command left: how long it took and the lanes it said it drew."""

    seconds: float
    motions: tuple[MotionLane, ...]


def motion_document(
    *, fps: int, width: int, height: int, seconds: float, words: Sequence[Word], cues: Mapping[str, float]
) -> dict[str, object]:
    """What a section's command reads: the frame, the length, every spoken word and every cue's second.

    Every second is on the section's own clock, which is the clock the take's words and the cue
    seconds are already on, so a renderer keys a keyframe on a cue as `round(cue * fps)` frames.
    """
    return {
        "fps": fps,
        "width": width,
        "height": height,
        "seconds": round(seconds, 3),
        "frames": round(seconds * fps),
        "words": [{"word": word.word, "start": word.start, "end": word.end} for word in words],
        "cues": dict(cues),
    }


def filled(command: Sequence[str], words: Mapping[str, Callable[[], str]]) -> list[str]:
    """The command with every placeholder it names replaced, each path worked out only when it is named."""
    out: list[str] = []
    for word in command:
        for name, value in words.items():
            mark = f"{{{name}}}"
            if mark in word:
                word = word.replace(mark, value())
        out.append(word)
    return out


def run_program(
    command: Sequence[str],
    *,
    root: Path,
    out: Path,
    words: Mapping[str, Callable[[], str]],
    timeout: float,
    what: str,
    check: Callable[[], None] | None = None,
) -> float:
    """Run one command a project names in a scratch folder, and answer how many seconds it took to write `out`.

    Every word that names a project file by a relative path is handed over as that file's absolute
    path, and every placeholder as its own, so the command finds what it was named while it runs in
    an empty folder of its own rather than in the project. It is given the scrubbed environment
    `program_environment` builds, never the process's own, so a credential or a proxy's password a
    host left in its environment does not reach it. Neither keeps it from reading a file by its
    absolute path: a program runs with the user's rights. A command that fails, outlives the
    machine's tool limit or writes no video is a `ToolError` naming `what`, and a run that is
    cancelled while the command works stops it and every process it started. `check` raises when
    the caller no longer wants the video, such as a pool another section has halted, and stops the
    command the same way. `out` is the draft a caller moves onto the file once this has answered,
    so no file is there before the command runs.
    """
    files = project_files(root, command)
    argv = filled([str(files[word].absolute()) if word in files else word for word in command], words)
    began = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="decktalk-program-") as scratch:
        try:
            # The program leads a group of its own where the platform has them, so stopping it stops every
            # helper it started. A Ctrl-C reaches it through this process, which stops it below.
            proc = subprocess.Popen(
                argv,
                cwd=scratch,
                env=program_environment(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                process_group=None if sys.platform == "win32" else 0,
            )
        except OSError as cannot:
            raise ToolError(f"{what} could not start ({cannot}).") from None
        with proc:
            try:
                said = _waited(proc, timeout, what, check)
            except BaseException:
                _stop(proc)
                raise
    traced(log, what, argv, code=proc.returncode, seconds=time.monotonic() - began, said=said)
    if proc.returncode != 0:
        raise ToolError(f"{what} failed with exit {proc.returncode}: {tail(said)}")
    if not out.is_file():
        raise ToolError(f"{what} wrote no video at {out.name}.")
    return round(time.monotonic() - began, 3)


def _stop(proc: subprocess.Popen[bytes]) -> None:
    """Kill the program and every helper it started, so nothing goes on drawing a video nobody is waiting for.

    A renderer such as `npx remotion` is a launcher whose work is done by the processes under it, and
    killing the launcher alone leaves them writing the draft and holding the machine.
    """
    if sys.platform != "win32":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            # silent: a group that is already gone has nothing left to stop.
            pass
    proc.kill()


def _waited(proc: subprocess.Popen[bytes], timeout: float, what: str, check: Callable[[], None] | None) -> bytes:
    """What the program wrote to stderr once it ended, refused when the run is cancelled or its time runs out.

    The wait is cut into the same short polls an ffmpeg call is, so a cancelled run or a halted pool
    is not held for as long as a slow program takes to finish.
    """
    cancel = ffmpeg.bound_cancel()
    deadline = time.monotonic() + timeout
    while True:
        try:
            return proc.communicate(timeout=ffmpeg.POLL_SECONDS)[1]
        except subprocess.TimeoutExpired:
            # silent: the program is still working, so the reasons to stop it are looked at below.
            pass
        if cancel is not None:
            cancel.check()
        if check is not None:
            check()
        if time.monotonic() > deadline:
            raise ToolError(f"{what} ran past the {timeout:g} seconds tools.timeout_seconds allows.")


def run_command(
    command: Sequence[str],
    *,
    root: Path,
    work: Path,
    out: Path,
    document: Mapping[str, object],
    timeout: float,
    label: str,
    check: Callable[[], None] | None = None,
) -> Rendered:
    """Write the motion document, run a section's command, and read what it left."""
    work.mkdir(parents=True, exist_ok=True)
    motion = work / MOTION_FILE
    landings = work / LANDINGS_FILE
    motion.write_text(json.dumps(document, indent=1), encoding="utf-8")
    landings.unlink(missing_ok=True)
    words: dict[str, Callable[[], str]] = {
        "motion": lambda: str(motion),
        "out": lambda: str(out),
        "landings": lambda: str(landings),
        "python": lambda: sys.executable,
        "ffmpeg": ffmpeg.ffmpeg,
    }
    what = f"the render_command of {label}"
    seconds = run_program(command, root=root, out=out, words=words, timeout=timeout, what=what, check=check)
    return Rendered(seconds=seconds, motions=read_landings(landings, label))


def read_landings(path: Path, label: str) -> tuple[MotionLane, ...]:
    """The lanes a command said it drew, or none when it wrote none, refused when it wrote something else."""
    if not path.is_file():
        return ()
    try:
        return LANES.validate_json(path.read_bytes())
    except ValidationError as unread:
        raise ToolError(
            f"the render_command of {label} wrote {path.name} in a shape no lane has: {unread.error_count()} problems."
        ) from None


__all__ = [
    "LANDINGS_FILE",
    "LANES",
    "MOTION_FILE",
    "Rendered",
    "filled",
    "motion_document",
    "read_landings",
    "run_command",
    "run_program",
]
