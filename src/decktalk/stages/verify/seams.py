"""The three checks that read the shape of the film rather than one cue: starts, cuts and seams.

A section start must show a real picture past the dip to black, every take must be quiet past the
sound end the narration cuts it at, and a section that declares itself seamless must open on the
picture the section before it ended on.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from decktalk.artifacts import Take, Takes
from decktalk.findings import Code, Location, judge
from decktalk.inputs import Inputs
from decktalk.inputs.document import frame_dip
from decktalk.inputs.timeline import narration_offsets
from decktalk.machine.run import Run
from decktalk.media import audio, frames
from decktalk.media.frames import Decoded, Size, Wanted
from decktalk.pipeline import Stage
from decktalk.results import CutCheck, SeamCheck, StartCheck
from decktalk.stages.verify.plan import EPSILON, HALF_FRAME, frame_size

STEP_WINDOW_SECONDS = 0.05
"""Calibration: how much of the waveform either side of a cut the step is measured over.

A twentieth of a second is longer than one frame at every rate DeckTalk encodes at and shorter than
a syllable, so it reads the level the cut lands on rather than the phrase around it.
"""

SEAM_SEARCH_FRAMES = 3
"""Calibration: how many frames past a seamless cut are searched for the picture the section before it ended on.

The search only says how late a popping seam's picture arrived. A picture that arrives later than
this is not late, it is a different picture, and the row says the search ran out.
"""

TRAILING_FRAMES = 1.5
"""Truth: the last whole frame of a section sits one and a half frames before the cut that ends it."""


def start_checks(inputs: Inputs, run: Run, film: Path, starts: dict[int, float]) -> tuple[StartCheck, ...]:
    """One row per assembled section: the frame past the dip shows a real picture and not black."""
    verify = inputs.settings.verify
    rows: list[StartCheck] = []
    for number, at in starts.items():
        probe = at + verify.after_dip_seconds
        _mean, brightest = frames.luma_at(film, probe)
        rows.append(StartCheck(section=number, at_seconds=round(probe, 3), luma=round(brightest, 2)))
        if brightest <= verify.black_max_luma:
            run.found(
                judge(
                    Code.RECORD_BLACK,
                    f"section {number} opens at {at:.3f}s and the frame read at {probe:.3f}s is black, "
                    f"with a brightest luma of {brightest:.1f} against the {verify.black_max_luma:.0f} "
                    "a frame must pass to count as a picture.",
                    Location(where=f"section {number}", file=inputs.relative(film), section=number),
                    stage=Stage.VERIFY,
                )
            )
    return tuple(rows)


def cut_checks(
    inputs: Inputs, run: Run, film: Path, takes: Takes | None, starts: dict[int, float]
) -> tuple[CutCheck, ...]:
    """One row per spoken section: how loud its takes still are where they are cut, and how far the waveform steps.

    The narration plays each take up to its sound end and silence after it, so the narration before
    a section's cut is always quiet and says nothing. What a cut can slice is the sound a take still
    holds past its sound end, so the level is read there, from each take's own audio, and the row
    carries the loudest of its section's turns. A clip carries its own audio and is exempt. The step
    is read from the finished film either side of the cut, because a step is what a viewer hears.
    """
    verify = inputs.settings.verify
    if takes is None:
        return ()
    played = [section for section in inputs.document.sections if section.number in starts]
    offsets = narration_offsets(played, takes, starts)
    rows: list[CutCheck] = []
    placed = takes.placed
    for section in played:
        turns, at = takes.turns_of(section.number), placed.get(section.number)
        if not turns or at is None:
            continue
        speech = max(_past_the_cut(inputs, take, verify.cut_window_seconds) for take in turns)
        cut = round(offsets[section.number] + at.end, 3)
        step = _step_dbfs(film, cut)
        rows.append(
            CutCheck(section=section.number, at_seconds=cut, speech_dbfs=round(speech, 2), step_dbfs=round(step, 2))
        )
        if speech > verify.cut_max_dbfs:
            run.found(
                judge(
                    Code.CUT_SPEECH,
                    f"section {section.number}'s take is still sounding at {speech:.1f} dBFS in the "
                    f"{verify.cut_window_seconds:.2f}s after its sound end, where the narration cuts it, which is "
                    f"over the {verify.cut_max_dbfs:.1f} dBFS a silent cut must be under, so a word may be sliced in "
                    "two.",
                    Location(where=f"section {section.number}", file=inputs.relative(film), section=section.number),
                    stage=Stage.VERIFY,
                )
            )
    return tuple(rows)


def _past_the_cut(inputs: Inputs, take: Take, window: float) -> float:
    """How loud one take is in the window after its sound end, which is the sound the narration cuts away.

    A take that ends where its sound does holds nothing past the cut, and a take whose audio is not
    on disk has nothing to read, so both are silence.
    """
    left = min(window, take.duration_seconds - take.sound_seconds)
    path = inputs.take_places.find(take.digest).audio
    if left <= 0 or not path.is_file():
        return audio.RMS_SILENCE_DBFS
    return audio.rms_db(path, take.sound_seconds, left)


def _step_dbfs(film: Path, at: float) -> float:
    """How far the waveform steps across one cut, as the level after it less the level before it."""
    before = audio.rms_db(film, max(0.0, at - STEP_WINDOW_SECONDS), STEP_WINDOW_SECONDS)
    after = audio.rms_db(film, at, STEP_WINDOW_SECONDS)
    return after - before


@dataclass(frozen=True)
class Seam:
    """One seamless cut: the section it opens, the cut's second, and the two frames either side of it."""

    section: int
    cut: float
    last: float  # the outgoing section's last whole frame
    opening: float  # the incoming section's first frame past any dip


def planned_seams(inputs: Inputs, starts: dict[int, float]) -> list[Seam]:
    """Every assembled section that declares itself seamless and follows an assembled section.

    The frames compared sit outside any dip, so a fade to black is never taken for a jump.
    """
    fps = inputs.settings.video.fps
    flags = inputs.document.fade_flags
    dip = frame_dip(inputs.document.transition.dip_seconds, fps)
    sections = inputs.document.sections
    seams: list[Seam] = []
    for previous, section in pairwise(sections):
        if not section.seamless or section.number not in starts or previous.number not in starts:
            continue
        cut = starts[section.number]
        last = cut - (dip if flags.get(previous.key, (False, False))[1] else 0.0) - TRAILING_FRAMES / fps
        opening = cut + (dip if flags.get(section.key, (False, False))[0] else 0.0) - HALF_FRAME / fps
        seams.append(Seam(section=section.number, cut=cut, last=last, opening=max(opening, cut)))
    return seams


def want_seams(inputs: Inputs, seams: list[Seam], wanted: Wanted) -> None:
    """Add the frames every seam compares, the opening and the few after it, to the film's one plan."""
    fps = inputs.settings.video.fps
    size = frame_size(inputs.settings)
    for seam in seams:
        wanted.point(size, seam.last, *(seam.opening + step / fps for step in range(SEAM_SEARCH_FRAMES + 1)))


def seam_checks(inputs: Inputs, run: Run, film: Path, seams: list[Seam], decoded: Decoded) -> tuple[SeamCheck, ...]:
    """One row per seamless cut, and `CUT_POP` for each one whose opening frame visibly changes across it.

    The recorder steps the section clock, so a seamless section opens on the very frame the one
    before it ended on, and a picture that arrives even one frame later is a frame a viewer sees
    jump. The drift is the distance from the cut to the first frame of the incoming section that
    still shows what the outgoing one ended on, which tells the author how late that picture was.
    """
    verify = inputs.settings.verify
    fps = inputs.settings.video.fps
    size = frame_size(inputs.settings)
    rows: list[SeamCheck] = []
    for seam in seams:
        drift, share = _drift(
            decoded, seam.last, seam.opening, fps, size, verify.probe_diff_luma, verify.cut_change_max_percent
        )
        rows.append(SeamCheck(section=seam.section, at_seconds=round(seam.cut, 3), drift_seconds=drift))
        if share > verify.cut_change_max_percent:
            run.found(
                judge(
                    Code.CUT_POP,
                    f"section {seam.section} declares itself seamless and {share:.2f} percent of the picture "
                    f"changes across its cut at {seam.cut:.3f}s, which is over the "
                    f"{verify.cut_change_max_percent:.2f} percent a join may show, so the seam is visible.",
                    Location(where=f"section {seam.section}", file=inputs.relative(film), section=seam.section),
                    stage=Stage.VERIFY,
                )
            )
    return tuple(rows)


def _drift(
    film: Decoded, last: float, opening: float, fps: int, size: Size, level: int, limit: float
) -> tuple[float, float]:
    """(how far past the cut the outgoing picture is found, in seconds, and the share the opening frame changes).

    The first frame of the incoming section is compared with the outgoing section's last frame, and
    that share alone is what a viewer sees at the cut. A seam that matches straight away has drifted
    by nothing. When it does not match, the next few frames are read too, so the row can say how
    many frames late the outgoing picture arrived.
    """
    opened = film.changed(last, opening, level=level, size=size)
    if opened <= limit:
        return 0.0, round(opened, 2)
    for step in range(1, SEAM_SEARCH_FRAMES + 1):
        if film.changed(last, opening + step / fps, level=level, size=size) <= limit + EPSILON:
            return round(step / fps, 3), round(opened, 2)
    return round(SEAM_SEARCH_FRAMES / fps, 3), round(opened, 2)


__all__ = [
    "SEAM_SEARCH_FRAMES",
    "STEP_WINDOW_SECONDS",
    "Seam",
    "cut_checks",
    "planned_seams",
    "seam_checks",
    "start_checks",
    "want_seams",
]
