"""Judge without writing what a stage reads, and price the narration a build would buy, before any second is bought.

    script.py   what the voice would read out or swallow, and what it may misread
    freeze.py   which two frozen states each cue is measured between
    scan.py     drawing those states and reading what the difference between two of them means

`check` is the one command that says what a voiced build's narration would cost and what the build
would show while both can still be changed for nothing. It plans the takes the way `narrate` would,
prices them, resolves every cue against the words those takes will carry, reads the catalog each
page publishes, and freezes the frames either side of every cue so a reveal that would not be
measured is met here rather than after the money is gone. The score is priced by its own
stage, so a sound is never in this price, and a project that declares a score is told so and
pointed at `decktalk score`, because a build with leave to spend buys both.

It has two scope flags and no others, because neither names a stage a run could skip nor a setting a
project could change. Without pages it judges the script, the cue phrases and the take plan with no
browser at all and says which judgements it could not reach, so a hook that has no browser still
prices the narration and reads its script. Every judgement that scaffolds a `cues.json` row reads the
catalog a page publishes, so a new deck gets those rows from a run with pages. Without frames it keeps the
browser and the catalog and drops the freeze comparison.

Nothing it writes is a deliverable: the frozen frames and the storyboard are there to be looked at,
and `cue` still owns `build/cue-times.json`.
"""

from __future__ import annotations

import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path

from decktalk.artifacts import TurnKey
from decktalk.errors import InputError
from decktalk.events import Level
from decktalk.files import current_text
from decktalk.findings import Code, Finding, Location, ProjectPath, Severity, judge
from decktalk.inputs import Inputs, programs
from decktalk.inputs.document import PageSection
from decktalk.inputs.script import ScriptSection, Turn
from decktalk.machine.run import Run
from decktalk.media.browser import UNTRUSTED
from decktalk.media.pagereport import MeasuredScene, PageReport
from decktalk.pagescan import Slides, asset_findings, page_findings, scene_entry, slide_cues
from decktalk.pictures import ProjectPage, pictures
from decktalk.pictures.sheet import Sheet, section_voices, write_page
from decktalk.results import BillingBasis, CheckResult, Layer, Panel, SectionCues, counted
from decktalk.settings import PROJECT_FILE, VOICES_TABLE
from decktalk.speech import VoiceInForce, canonical_text
from decktalk.stages import selects
from decktalk.stages.check.scan import (
    judged_pages,
    landing_findings,
    opening_panels,
    seam_findings,
    static_findings,
)
from decktalk.stages.check.script import (
    order_findings,
    pause_findings,
    script_findings,
    unused_voices,
    voice_findings,
)
from decktalk.stages.cost import Buy, cost_of
from decktalk.stages.cue.catalog import cue_findings, declared_cues
from decktalk.stages.cue.resolve import Resolved, resolve_sections
from decktalk.stages.narrate import TakeStates, take_states, turns_to_retake
from decktalk.stages.narrate.plan import dropped_pauses, no_voice_note
from decktalk.stages.verify import opted_out

NEEDS_A_PAGE: tuple[Code, ...] = (
    Code.CUE_UNLISTED,
    Code.CUE_UNKNOWN,
    Code.CUE_OVERLAP,
    Code.PAGE_MOTION_OVERRUN,
    Code.PAGE_STAGGER_OVERRUN,
    Code.PAGE_NO_DESCRIPTION,
    Code.PAGE_SWAP_APART,
    Code.PAGE_CDN_ASSET,
)
"""Every judgement that needs the catalog a page publishes, which a run without pages cannot reach."""

NEEDS_A_FRAME: tuple[Code, ...] = (
    Code.CUE_NO_CHANGE,
    Code.CUE_THIN_CHANGE,
    Code.PAGE_THIN_DRAW,
    Code.CUT_POP,
)
"""Every judgement that needs two frozen frames, which a run without frames cannot reach."""


@dataclass
class Look:
    """What one pass over the pages published, judged and drew."""

    findings: list[Finding] = field(default_factory=list)
    panels: list[Panel] = field(default_factory=list)
    catalogs: dict[str, tuple[MeasuredScene, ...]] = field(default_factory=dict)


def check(
    inputs: Inputs,
    run: Run,
    *,
    paths: Sequence[Path] = (),
    only: Sequence[int] | None = None,
    pages: bool = True,
    frames: bool = True,
    turns: Sequence[tuple[int, int]] = (),
    takes: Sequence[str] = (),
) -> CheckResult:
    """Judge the script, the cue file and the pages, and price the narration a voiced build would buy.

    `turns` and `takes` name turns to make again, as `narrate` reads them: the check then judges their
    sections and prices those turns alone, which is what that `narrate` would buy.
    """
    for found in program_findings(inputs):
        run.found(found)
    retake = turns_to_retake(inputs, only, replace_voiced=False, turns=turns, takes=takes)
    if retake:
        only = sorted({key.section for key in retake})
    wanted = selects(only)
    script = inputs.relative(inputs.script_path)
    parsed = _script_sections(inputs, run)
    spoken = [one for one in parsed if one.number not in inputs.document.clip_numbers and wanted(one.number)]
    markdown = current_text(inputs.script_path)
    voiced = _voice_findings(inputs, markdown, parsed, script) if parsed else []
    ordered = order_findings(markdown, parsed, script=script)
    for found in (*voiced, *ordered, *script_findings(markdown, spoken, script=script)):
        run.found(found)

    extra = _named_pages(inputs, paths)
    if any(found.severity is Severity.ERROR for found in voiced):
        run.note(UNREAD_VOICES)
        spoken = []
    states = _states(inputs, run, spoken, retake)
    cost = states.plan(spend=True).cost
    if not retake:
        _name_the_score(inputs, run)
    resolved, times = _resolve(inputs, run, states, wanted)
    sections = [one for one in inputs.document.page_sections if wanted(one.number)]

    looked = _look(inputs, run, sections, extra, times, frames=frames) if pages else _unreached(run, frames=frames)
    if pages:
        for found in _two_way(inputs, looked, sections, wanted):
            run.found(found)
    for found in looked.findings:
        run.found(found)
    voices = section_voices(inputs, parsed)
    title = inputs.document.name
    sheet = write_page(inputs.workspace, looked.panels, title=title, voices=voices) if looked.panels else None
    if sheet is not None:
        run.wrote(sheet)
    return run.result(
        CheckResult,
        judged=_judged(inputs, script, resolved, sections if pages else (), extra if pages else ()),
        pages_opened=pages,
        frames_compared=pages and frames,
        cost=cost,
        storyboard=None if sheet is None else inputs.relative(sheet),
    )


# ---- the programs the project names --------------------------------------------------------------

DOES = {
    programs.REFUSE: "so record refuses it",
    programs.ASK: "so record asks at a terminal before it starts and refuses without one",
    programs.RUN: "so record starts it",
}
"""What `record` does with a program under each answer `[record] programs` takes, as a finding says it."""


def program_findings(inputs: Inputs) -> list[Finding]:
    """One warning per program the project names, said before anything else is judged and before any of them runs.

    Every render section's program is listed whether or not its recording still stands, because a
    reviewer reads what the project can start rather than what this checkout happens to lack.
    """
    record = inputs.settings.record
    does = "so record refuses it" if record.page_policy == UNTRUSTED else DOES[record.programs]
    return [
        judge(
            code=Code.PROGRAM_NAMED,
            message=(
                f"{program.named_by} runs `{program.shown}` with your user's rights, and it can read every file "
                f"you can, .env included. {programs.KEY} is {record.programs} and record.page_policy is "
                f"{record.page_policy} on this machine, {does}."
            ),
            location=Location(where=program.named_by, file=Path(PROJECT_FILE), section=program.section),
        )
        for program in inputs.programs()
    ]


# ---- the files the author writes ---------------------------------------------------------------


def _script_sections(inputs: Inputs, run: Run) -> list[ScriptSection]:
    """Every section of the script, or a judgement and no sections when it cannot be read."""
    try:
        return list(inputs.script())
    except InputError as refused:
        where = inputs.relative(inputs.script_path)
        reason = str(refused).rstrip(".")
        run.found(
            judge(
                Code.FILE_MISSING,
                f"{where.as_posix()} cannot be read as a script, so nothing was planned from it: {reason}.",
                Location(where=where.as_posix(), file=where),
            )
        )
        return []


UNREAD_VOICES = "The script names voices this project cannot read, so no take was planned or priced."
"""What a check says when a voice direction would refuse narrate, which is why it priced nothing."""


def _voice_findings(inputs: Inputs, markdown: str, sections: Sequence[ScriptSection], script: Path) -> list[Finding]:
    """Every voice direction narrate would refuse, then every voice the project declares and no turn is read by.

    A voice is unused only when the project wrote its table, because the default a project declares no
    table for is never named in `decktalk.toml` to be warned about there.
    """
    names = tuple(inputs.voices)
    found = voice_findings(markdown, names, script=script)
    text = current_text(inputs.root / PROJECT_FILE)
    declared = tomllib.loads(text).get(VOICES_TABLE, {}) if text else {}
    written = tuple(name for name in names if name in declared)
    project = Path(PROJECT_FILE)
    return found + unused_voices(sections, written, inputs.default_voice, script=script, project=project, text=text)


def _states(inputs: Inputs, run: Run, spoken: Sequence[ScriptSection], retake: Sequence[TurnKey]) -> TakeStates:
    """The take state of each spoken section, every timed pause a voice would drop, and each voice with no id.

    `retake` is the turns the priced run makes again, which its plan voices alone.
    """
    if spoken:
        script = inputs.relative(inputs.script_path)
        for found in pause_findings(dropped_pauses(inputs, list(spoken)), script=script):
            run.found(found)
        reading: dict[str, list[Turn]] = {}
        for one in spoken:
            for turn in one.turns:
                reading.setdefault(inputs.voice_of(turn).name, []).append(turn)
        for name, turns in reading.items():
            voice = inputs.voices[name]
            run.note(_reads(inputs, voice, turns))
            if not voice.named:
                run.note(no_voice_note(voice))
    return take_states(inputs, spoken, retake=retake)


SCORE_UNPRICED = (
    "This price is the narration alone. The project declares a score, which `decktalk build --spend` also buys "
    "when it is not yet bought, and `decktalk score --no-spend` prices it and buys nothing."
)
"""What a check says beside its price when the project declares a sound, so the price is never read as the build's."""


def _name_the_score(inputs: Inputs, run: Run) -> None:
    """Say that the price leaves out the score when the project declares one, and which command prices it."""
    score = inputs.document.score
    if score.music is not None or score.ambience is not None or score.effects:
        run.note(SCORE_UNPRICED)


def _reads(inputs: Inputs, voice: VoiceInForce, turns: Sequence[Turn]) -> str:
    """The note that says how much of the script one voice reads, on which provider, and at what bill."""
    characters = sum(len(canonical_text(turn.pieces)) for turn in turns)
    if voice.free:
        bill = "which bills nothing"
    elif voice.billing is BillingBasis.UNDECLARED:
        bill = "which declares no bill"
    else:
        priced = cost_of(inputs, [Buy(characters=characters, sections=(), voice=voice)])
        # A rate nobody stated is the default of zero, and printing it as a price would contradict the
        # sentence after it, which says the run cannot be priced.
        if priced.price_layer is Layer.DEFAULT:
            bill = f"at a rate {priced.price_key or 'its provider table'} does not state"
        else:
            bill = f"at {priced.rate}"
    return (
        f"The voice {voice.name} reads {counted(len(turns), 'turn')} of {counted(characters, 'character')} on "
        f"{voice.provider}, {bill}."
    )


def _resolve(
    inputs: Inputs, run: Run, states: TakeStates, wanted: Callable[[int], bool]
) -> tuple[tuple[SectionCues, ...], dict[int, dict[str, float]]]:
    """Every cue resolved against the words a voiced run would leave, and the seconds they landed on.

    The words are the ones each section will have after the build this check is pricing, which is a
    held take's own words or the evenly spaced words of a placeholder, so a cue phrase is judged
    before anything is voiced rather than after. A phrase a section speaks more than once is said
    here as `cue` says it, because this is the last moment to choose the occurrence before a build
    records the first one.
    """
    sections, found, notes = planned_cues(inputs, states, wanted)
    for one in found:
        run.found(one)
    for said in (said for number in sorted(notes) for said in notes[number]):
        run.note(said, level=Level.WARNING)
    times = {
        block.section: {row.id: row.seconds for row in block.cues if row.seconds is not None} for block in sections
    }
    return sections, times


def planned_cues(inputs: Inputs, states: TakeStates, wanted: Callable[[int], bool]) -> Resolved:
    """Every wanted section's cues resolved against the words its takes would hold after a voiced run.

    No page is opened and nothing is bought, so a build that may spend asks this before `narrate`
    buys a take for a script whose cue phrase it never speaks.
    """
    planned = {number: states.planned_words(number) for number in states}
    return resolve_sections(
        [block for block in inputs.cues() if wanted(block.number)],
        {number: found.words for number, found in planned.items()},
        clips=inputs.document.clip_numbers,
        estimated={number for number, found in planned.items() if found.estimated},
        cues_file=inputs.relative(inputs.cues_path),
        cues_text=inputs.cues_text(),
    )


def _named_pages(inputs: Inputs, paths: Sequence[Path]) -> tuple[str, ...]:
    """Every page a caller named on the command line, as the project sees it."""
    return tuple(dict.fromkeys(inputs.relative(inputs.path(one)).as_posix() for one in paths))


def _judged(
    inputs: Inputs,
    script: Path,
    resolved: Sequence[SectionCues],
    sections: Sequence[PageSection],
    extra: Sequence[str],
) -> tuple[ProjectPath, ...]:
    """Every file and page this call judged, project-relative and in the order it met them."""
    files: list[Path] = [script]
    if resolved or inputs.cues_path.is_file():
        files.append(inputs.relative(inputs.cues_path))
    return tuple(files) + tuple(Path(page) for page in judged_pages(sections, extra))


# ---- the pages ---------------------------------------------------------------------------------


def _unreached(run: Run, *, frames: bool) -> Look:
    """Say which judgements a run with no browser could not reach, and give back an empty look."""
    missed = ", ".join(code.name for code in (*NEEDS_A_PAGE, *NEEDS_A_FRAME))
    run.note(f"no page was opened, so these judgements were not reached: {missed}.")
    if frames:
        run.note("No frame was frozen, because no page was opened.")
    return Look()


def _look(
    inputs: Inputs,
    run: Run,
    sections: Sequence[PageSection],
    extra: Sequence[str],
    times: Mapping[int, Mapping[str, float]],
    *,
    frames: bool,
) -> Look:
    """Open every page once, keep what it published, and judge as much of it as this run asked for."""
    files = judged_pages(sections, extra)
    looked = Look()
    if not files:
        return looked
    with pictures(inputs, run) as made:
        opened: dict[str, ProjectPage] = {}
        for page in files:
            if not inputs.path(page).exists():
                continue
            drawn = made.page()
            opened[page] = drawn
            report = drawn.reports([page]).get(page)
            looked.findings += _page_judgements(report, drawn.assets.external, where=page)
            if report is not None and report.catalog:
                looked.catalogs[page] = report.catalog
        _sections(inputs, run, sections, times, looked=looked, opened=opened, frames=frames)
    return looked


def _page_judgements(report: PageReport | None, external: Sequence[str], *, where: str) -> list[Finding]:
    """What one page said about itself and what it reached for, judged once per page rather than per section."""
    said = page_findings(report, page=where) if report is not None else []
    return [*said, *asset_findings(external, where=where)]


def _sections(
    inputs: Inputs,
    run: Run,
    sections: Sequence[PageSection],
    times: Mapping[int, Mapping[str, float]],
    *,
    looked: Look,
    opened: Mapping[str, ProjectPage],
    frames: bool,
) -> None:
    """Judge every named section from the catalog its page published, and freeze its frames when asked."""
    sheet = Sheet(inputs, run, opened, inputs.workspace.frames_dir)
    slides: dict[int, Slides] = {}
    skipped = opted_out(inputs)
    for section in sections:
        run.check()
        entry = scene_entry(looked.catalogs.get(section.page), section.scene)
        if entry is None:
            run.note(
                f"section {section.number} plays scene {section.scene} of {section.page}, which published no "
                "catalog, so nothing about its slides could be judged."
            )
            continue
        found = slide_cues(entry)
        if found is None:
            continue
        slides[section.number] = found
        resolved = times.get(section.number, {})
        opted = {cue for number, cue in skipped if number == section.number}
        looked.findings += static_findings(
            entry, resolved, where=section.page, section=section.number, settings=inputs.settings, opted=opted
        )
        if not frames:
            continue
        looked.findings += landing_findings(sheet, section, entry, found, resolved, skipped=skipped)
        opening_panels(sheet, section, found, resolved)
    if frames:
        looked.findings += _seams(sheet, sections, slides, times)
    looked.panels += sheet.panels


def _seams(
    sheet: Sheet,
    sections: Sequence[PageSection],
    slides: Mapping[int, Slides],
    times: Mapping[int, Mapping[str, float]],
) -> list[Finding]:
    """One judgement per section that declares `seamless` and follows another page section."""
    found: list[Finding] = []
    for previous, section in pairwise(sections):
        if section.seamless:
            found += seam_findings(sheet, previous, section, slides, times)
    return found


def _two_way(
    inputs: Inputs, looked: Look, sections: Sequence[PageSection], wanted: Callable[[int], bool]
) -> list[Finding]:
    """Every moment with no row and every row no page declares, from the catalogs this run read live."""
    declared = declared_cues(looked.catalogs, sections)
    cued = [block for block in inputs.cues() if wanted(block.number)]
    return cue_findings(declared, cued, cues_path=inputs.cues_path, root=inputs.root)


__all__ = ["NEEDS_A_FRAME", "NEEDS_A_PAGE", "Look", "check", "planned_cues"]
