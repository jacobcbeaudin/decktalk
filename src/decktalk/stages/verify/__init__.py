"""Stage six: the one read-only stage, over the finished film and the logs that made it.

    plan.py      the probe arithmetic, with no ffmpeg, no file and no project
    measure.py   the measurements behind the plan, the onset scan and the cue loop
    seams.py     the start, cut and seam checks

The cue and seam frames are decoded once. The cues and the seams first say which frames they will
read, the film is streamed through that one plan at each size a comparison needs, and every
comparison is then made in this process on the frames that were kept. Each section start reads its
one frame on its own.

`verify` measures five things. Every section must open on a real picture past its dip to black. The
narration must be quiet in the window before each cut, so no cut lands on a word. A section that
declares itself seamless must open on the picture the section before it ended on. And every cue must
change the picture, by enough to be seen, within the offset limit of the word it was promised to,
with every declared motion around it masked out. And every declared motion must depart and arrive
on its own lane within that same limit of its words.

It repeats what each recording log already judged rather than measuring it again, so a page that
threw or an equation that was never typeset is still a finding after the build that recorded it, and
after a build somebody else recorded.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from decktalk.errors import NotBuiltError
from decktalk.events import Level
from decktalk.findings import Code, Finding, Location, judge
from decktalk.inputs import Inputs
from decktalk.machine.run import Run
from decktalk.media import ffmpeg, frames
from decktalk.pipeline import Artifact, Stage
from decktalk.results import VerifyResult
from decktalk.stages import selects
from decktalk.stages.cue import seconds_now
from decktalk.stages.verify.measure import (
    cue_checks,
    film_starts,
    landing_checks,
    planned_cues,
    section_lanes,
    unmeasured_render,
    want_cues,
    want_landings,
)
from decktalk.stages.verify.plan import default_checks, opted_out, thin_change
from decktalk.stages.verify.seams import cut_checks, planned_seams, seam_checks, start_checks, want_seams

__all__ = ["opted_out", "thin_change", "verify"]


def verify(inputs: Inputs, run: Run, *, only: Sequence[int] | None = None) -> VerifyResult:
    """Measure the finished film against the clock the earlier stages promised it would keep."""
    film = inputs.workspace.film
    if not film.exists():
        raise NotBuiltError(
            f"{inputs.relative(film)} is not there, so there is nothing to measure.",
            hint=Artifact.FINAL.next_step,
        )
    starts, total = film_starts(inputs, film)
    if not starts:
        raise NotBuiltError(
            f"{inputs.relative(inputs.workspace.final_dir).as_posix()} holds no placements file and no section "
            "was cut, so the film has no shape to read.",
            hint=Artifact.FINAL.next_step,
        )
    if inputs.placements() is None:
        run.note("The film has no placements file, so verify read where each section starts from the section files.")
    wanted = selects(only)
    kept = {number: at for number, at in starts.items() if wanted(number)}
    _require_recording_logs(inputs, kept)
    _repeat_recorded(inputs, run, wanted)
    _unmeasured_renders(inputs, run, wanted)
    # Each section's lanes are read once here, and every cue and landing of it reads these.
    every = {number: section_lanes(inputs, number, starts[number]) for number in starts}
    _placed(inputs, run, wanted)
    checks = default_checks(inputs.cue_times(), list(kept))
    cues = planned_cues(inputs, run, starts, total, checks, opted_out(inputs), every)
    seams = planned_seams(inputs, kept)
    wanted = frames.Wanted()
    want_cues(inputs, cues, wanted)
    want_seams(inputs, seams, wanted)
    lanes = want_landings(inputs, {number: every[number] for number in kept}, wanted)
    decoded = frames.decode(film, wanted)
    return run.result(
        VerifyResult,
        film=inputs.relative(film),
        film_seconds=round(ffmpeg.probe_duration(film), 3),
        starts=start_checks(inputs, run, film, kept),
        cuts=cut_checks(inputs, run, film, inputs.takes(), kept),
        seams=seam_checks(inputs, run, film, seams, decoded),
        cues=cue_checks(inputs, run, film, cues, decoded),
        motions=landing_checks(inputs, run, film, lanes, decoded),
    )


def _require_recording_logs(inputs: Inputs, kept: dict[int, float]) -> None:
    """Refuse a film whose recorded sections came without their recording logs.

    A log holds what the recorder judged and the motion the page declared, so a verify without it
    repeats no finding and measures no motion, which would read as a pass. A section the film filled
    with black was never recorded and needs none.
    """
    placed = inputs.placements()
    filled = {row.section for row in placed.sections if row.substitute is not None} if placed is not None else set()
    missing = [
        section
        for section in inputs.document.recorded_sections
        if section.number in kept
        and section.number not in filled
        and not inputs.workspace.recording_log(section.key).is_file()
    ]
    if not missing:
        return
    named = _listed([str(section.number) for section in missing])
    logs = _listed([inputs.relative(inputs.workspace.recording_log(section.key)).as_posix() for section in missing])
    said = (
        f"the film plays section {named} as recorded, and {logs} is not there, so verify would repeat none of "
        "its recording's findings and measure none of its motion."
        if len(missing) == 1
        else f"the film plays sections {named} as recorded, and {logs} are not there, so verify would repeat none of "
        "their recordings' findings and measure none of their motion."
    )
    raise NotBuiltError(
        said,
        hint=f"Keep {inputs.relative(inputs.workspace.recordings_dir).as_posix()}/ beside the film it was "
        f"recorded for. {Artifact.RECORDINGS.next_step}",
    )


def _listed(names: list[str]) -> str:
    """The names as a sentence lists them, with commas and a closing `and`, so a refusal reads as prose."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _repeat_recorded(inputs: Inputs, run: Run, wanted: Callable[[int], bool]) -> None:
    """Report again what every recording log judged, which this stage repeats and never re-measures."""
    for section in inputs.document.recorded_sections:
        if not wanted(section.number):
            continue
        log = inputs.recording_log(section.key)
        if log is None:
            continue
        for found in log.findings:
            run.found(found)


def _unmeasured_renders(inputs: Inputs, run: Run, wanted: Callable[[int], bool]) -> None:
    """Say, once a section, that a rendered picture with no landings leaves every cue of that section unmeasured."""
    for section in inputs.document.sections:
        if wanted(section.number) and unmeasured_render(inputs, section.number):
            run.note(
                f"Section {section.number} was drawn by its render_command, which wrote no landings, so verify "
                "measured none of its cues. Have the command write {landings} to measure them.",
                level=Level.WARNING,
            )


def _placed(inputs: Inputs, run: Run, wanted: Callable[[int], bool]) -> None:
    """One judgement per cue whose second on disk is missing, or was placed from another `cues.json` or other words.

    The cue times are compared with the cue file row by row. A cue whose phrase or nudge differs from
    the one its second was placed from, a cue the times do not list, and a second placed for a cue the
    file no longer declares all mean the times are older than the file, which a build puts right. Only
    a cue whose own phrase was matched and found nowhere is one the script does not speak. Telling the
    two apart matters, because blaming the script for a phrase it speaks sends an author to edit a
    sentence that was never wrong.

    Every cue is also resolved again against the words on disk. The film is otherwise measured against
    the second its recorder was handed, so a section voiced again and recorded with no `cue` run
    between would show each reveal where the old take spoke its word and still pass.
    """
    times = inputs.cue_times()
    where = inputs.relative(inputs.cues_path)
    cued = [block for block in inputs.cues() if wanted(block.number)]
    now = seconds_now(inputs, cued) if inputs.takes() is not None else {}
    for block in cued:
        rows = {row.id: row for row in times.rows(block.number)} if times is not None else {}
        for cue in block.cues:
            row = rows.get(cue.id)
            here = Location(where=cue.id, file=where, section=block.number, cue=cue.id)
            if times is not None and (
                row is None or row.phrase != cue.phrase or row.nudge_seconds != cue.offset_seconds
            ):
                placed = "no second at all" if row is None else f"a second placed for {row.phrase!r}"
                run.found(
                    _stale(
                        f"cues.json asks for {cue.id} on {cue.phrase!r} and the cue times hold {placed}",
                        "cues.json",
                        here,
                    )
                )
            elif row is not None and now.get((block.number, cue.id), row.seconds) != row.seconds:
                run.found(
                    _stale(
                        f"the words section {block.number} speaks now place {cue.id} at "
                        f"{_second(now[block.number, cue.id])} and the cue times hold {_second(row.seconds)}",
                        "the narration",
                        here,
                    )
                )
            elif row is None or row.seconds is None:
                run.found(
                    judge(
                        Code.CUE_UNRESOLVED,
                        f"the cue {cue.id} lands on the phrase {cue.phrase!r}, which section {block.number} does "
                        "not speak, so there is no second to place it at and the film never plays it.",
                        here,
                        stage=Stage.VERIFY,
                    )
                )
        declared = {cue.id for cue in block.cues}
        for gone in sorted(set(rows) - declared):
            here = Location(where=gone, file=where, section=block.number, cue=gone)
            run.found(
                _stale(f"the cue times hold a second for {gone}, which cues.json no longer declares", "cues.json", here)
            )


def _second(seconds: float | None) -> str:
    """How a stale line names where a cue is placed, which is nowhere when its phrase is not spoken."""
    return "no second at all" if seconds is None else f"{seconds:.3f}s"


def _stale(what: str, newer: str, where: Location) -> Finding:
    """The judgement that the cue times on disk are older than `newer`, which names the way out."""
    return judge(
        Code.CUE_STALE,
        f"{what}, so the cue times are older than {newer} and the film was cut to moments nobody asks for "
        "now. Run `decktalk build` to place them again.",
        where,
        stage=Stage.VERIFY,
    )
