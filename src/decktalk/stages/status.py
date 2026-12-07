"""What the project's files say, what is built from them, what has gone stale, and what to do next.

    decktalk.toml   what this presentation is
    script.md       the narration this project speaks
    cues.json       which spoken phrase each moment lands on
    build/          everything the six stages have written so far

This is the one command that judges by reading rather than by producing. Reading the four input
files against each other is its work rather than its obstacle, so a file the loaders refuse is
reported here and never raised: a report that stopped on the first broken file would tell an author
about one problem at a time, and the point of asking is to learn all of them at once.

What to do next is read from `PIPELINE` and never from a chain of tests of its own. Each stage
declares the artifact it writes, so the first artifact that is not on disk names the stage that
writes it, and a stage added to the pipeline reaches this report with no line changed here. Once
everything is on disk, anything that moved since it was built names `build`, which keeps what did
not move and redoes the rest.

Each spoken section's take state is narrate's own, read through `take_states`: voiced, unchecked,
stale, placeholder or missing, with the clause that says why. So this report, `check`, `narrate` and
`watch` never disagree about a take, and the project is told to build exactly when a run that buys
nothing would change a take. A take damaged in every place that holds it is one error line, and its
section's row carries no take state. A takes directory that holds none of the takes the project
played is one warning line, and no build is named next, because a build would buy them again.

The takes directory keeps every voiced take the project ever made, so after a voice change or an
edit it holds takes no section plays. This report lists them with their size and never removes one, because
each is a paid record and its author decides with `git rm`. A take counts as played when the take
index or a section's current digest names it, so a report that cannot name the digests, with no
voice named, claims nothing about any take.

Whether a recording still stands is `record`'s rule, asked of `record`, because one rule decides
what a run skips and what this report calls stale and neither compares file times.

Whether the film and its measurement still stand is `kept.py`'s rule, which `build` asks too, so
this report names nothing next once the film on disk is the one the last build measured.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from pathlib import Path

from filelock import FileLock, Timeout
from pydantic import TypeAdapter, ValidationError

from decktalk.artifacts import (
    WORDS_SUFFIX,
    ProviderWords,
    TimedBy,
    UnreadableCache,
    UnreadablePaidRecord,
    alignment_match,
    is_placeholder,
)
from decktalk.artifacts.takes import TAKE_DIGEST
from decktalk.errors import DeckTalkError
from decktalk.events import AnyEvent, Level, StageStart
from decktalk.findings import Code, Location, judge
from decktalk.inputs import ClipSection, Inputs, PageSection, RecordedSection, RenderSection, Section
from decktalk.inputs.paths import at
from decktalk.inputs.script import spoken_words
from decktalk.inputs.workspace import EVENTS_SUFFIX
from decktalk.machine.run import Run
from decktalk.media import ffmpeg
from decktalk.page import Q
from decktalk.pipeline import PIPELINE, Stage
from decktalk.results import LiveRun, SectionKind, SectionStatus, StatusResult, TurnStatus, UnplayedTakes, VoiceStatus
from decktalk.stages.kept import BUILT, assembled, read_kept, verify_digest
from decktalk.stages.narrate import SectionTakeState, TakeStates, before_narrate, take_states
from decktalk.stages.record import TurnText, stale_recording

log = logging.getLogger(__name__)

LINE = TypeAdapter(AnyEvent)
"""The one reader of an event file, so a line this library cannot read is never taken for a run."""

BUILD = "build"
"""The command a stale project runs, which redoes what moved and keeps every stage whose inputs did not."""

DRAFT = {Stage.NARRATE: "--no-spend"}
"""The flag that makes a stage's first move the cheap one, which is the unpaid draft of the voice.

A project with no take index at all has never been narrated, so the move it is told to make is the
rehearsal that spends nothing. Every other stage costs only time, and so is named on its own.
"""


def next_command(inputs: Inputs, states: TakeStates | None, *, stale: bool = False) -> str | None:
    """The whole command to run next, read off the pipeline rather than worked out here, or None.

    The stages run in a fixed order and each declares what it writes, so the first artifact that is
    not on disk names the stage that writes it. A takes directory that holds none of the takes the
    project played names nothing, because a build would buy again what a renamed folder holds. Once
    everything is on disk, a project where anything has moved since it was built is told to build,
    because a build keeps every stage whose inputs did not move and redoes the rest, and a lone
    `verify` would measure a film its inputs no longer describe. A take has moved when a run that buys
    nothing would change it, which is what `states` says is not settled. `stale` is what the section
    rows already found, so the recordings are judged once. A film the last build made and measured
    from exactly these inputs leaves nothing to do, and a film nobody has measured yet is told to be
    measured.
    """
    for spec in PIPELINE:
        for artifact in spec.writes:
            if not BUILT[artifact](inputs):
                stage = artifact.written_by or spec.stage
                flag = DRAFT.get(stage)
                return f"decktalk {stage.value} {flag}" if flag else f"decktalk {stage.value}"
    if states is not None and any(state.takes_dir_gone for state in states.values()):
        return None
    kept = read_kept(inputs)
    made = assembled(inputs, kept)
    if stale or (states is not None and not states.settled) or (kept.assemble is not None and made is None):
        return f"decktalk {BUILD}"
    measured = kept.verify
    if made is not None and measured is not None and verify_digest(inputs, made, measured.options) == measured.digest:
        return None
    return f"decktalk {Stage.VERIFY.value}"


def source_of(section: Section) -> str:
    """The page or the file this section plays, as a reader would open it.

    A page is named with the scene it plays, because two sections of one deck differ by nothing
    else, and the word for that is the query key the runtime publishes rather than a second spelling
    of it here.
    """
    if isinstance(section, RenderSection):
        return " ".join(section.render_command)
    if isinstance(section, PageSection):
        return f"{section.page}?{Q.SCENE.value}={section.scene}"
    return section.clip


def _states(inputs: Inputs, run: Run) -> tuple[TakeStates | None, frozenset[int]]:
    """Every spoken section's take state, or None when the script cannot be read, and the sections refused.

    A take damaged in every place that holds it is refused for its section alone, so that refusal is
    one error line, its section is left out, and the rest are read again. Each pass leaves out the
    section the refusal named, so the reading ends, and the sections it named come back beside the
    states so no other reading reports the same damaged take again. A script that will not parse is
    reported by `judgements`, and every row then carries no take state, which is all this report can
    honestly say.
    """
    refused_sections: set[int] = set()
    try:
        sections = list(inputs.spoken())
    except DeckTalkError as unread:
        log.debug("The script did not parse, so no take state is read.", exc_info=unread)
        return None, frozenset()
    while True:
        try:
            return take_states(inputs, sections), frozenset(refused_sections)
        except DeckTalkError as refused:
            where = refused.location.section if refused.location is not None else None
            if where is None or all(section.number != where for section in sections):
                log.debug("The take states could not be read.", exc_info=refused)
                return None, frozenset(refused_sections)
            refused_sections.add(where)
            hint = f" {refused.hint}" if refused.hint else ""
            run.note(f"{refused}{hint}", level=Level.ERROR)
            sections = [section for section in sections if section.number != where]


def section_rows(
    inputs: Inputs, run: Run, states: TakeStates | None, refused: frozenset[int] = frozenset()
) -> tuple[SectionStatus, ...]:
    """One row per section: what it plays, what is on disk for it, and whether that is still true.

    `refused` names the sections whose take was refused as one line already, which is not said twice.
    """
    rows: list[SectionStatus] = []
    for section in inputs.document.sections:
        state = states.get(section.number) if states is not None else None
        recorded = isinstance(section, RecordedSection) and inputs.workspace.recording(section.key).is_file()
        rows.append(
            SectionStatus(
                section=section.number,
                key=section.key,
                kind=SectionKind.CLIP if section.is_clip else SectionKind.PAGE,
                source=source_of(section),
                take_state=state.state if state is not None else None,
                take_reason=state.reason if state is not None else None,
                turns=tuple(
                    TurnStatus(turn=one.turn.number, voice=one.voice.name, take_state=one.state, take_reason=one.reason)
                    for one in (state.turns if state is not None else ())
                ),
                voices=tuple(dict.fromkeys(one.voice.name for one in state.turns)) if state is not None else (),
                recorded=recorded,
                assembled=inputs.workspace.section_video(section.key).is_file(),
                recording_stale=_stale(inputs, run, section, state, recorded=recorded, said=section.number in refused),
            )
        )
    return tuple(rows)


def _stale(
    inputs: Inputs, run: Run, section: Section, state: SectionTakeState | None, *, recorded: bool, said: bool = False
) -> bool:
    """Whether the next build records this section again, with the parts that moved as one line.

    The turns are judged as the script has them, which is what `state` read, because the build
    narrates before it records: a turn whose words were edited since its take was made is named now,
    and not only after narrate has made its new take. A section with no take state is judged against
    its takes.

    A section whose words do not read, the provider's or the ones DeckTalk estimated for a placeholder,
    cannot be judged, so the refusal is one error line, with its own sentence and hint, and the row
    says nothing stale rather than ending the report. `said` is true when the take's own refusal is
    already a line, which then stands for this one.
    """
    if not recorded or not isinstance(section, RecordedSection):
        return False
    script = (
        [TurnText(one.turn.number, one.turn.spoken, one.voice.name) for one in state.turns]
        if state is not None
        else None
    )
    try:
        why = stale_recording(inputs, section, script)
    except (UnreadablePaidRecord, UnreadableCache) as unread:
        if not said:
            hint = f" {unread.hint}" if unread.hint else ""
            run.note(f"{unread}{hint}", level=Level.ERROR)
        return False
    if why is None:
        return False
    run.note(f"{why}, so it would be recorded again.", level=Level.WARNING)
    return True


def judgements(inputs: Inputs, run: Run) -> None:
    """Every file the project names and has not got, and every file it has that will not parse.

    A file that is absent is a `FILE_MISSING` error, because the next command cannot read it. A
    file that is there and will not parse has no code in the frozen list, so it is one sentence on
    the stream carrying the loader's own words, its file and its line.
    """
    _judge_input(inputs, run, inputs.script_path, inputs.script, missing=True)
    _judge_input(inputs, run, inputs.cues_path, inputs.cues, missing=False)
    for section in inputs.document.sections:
        if isinstance(section, RenderSection):
            continue
        named = section.page if isinstance(section, PageSection) else section.clip
        optional = isinstance(section, ClipSection) and section.optional
        path = inputs.path(named)
        if path.is_file() or optional:
            continue
        what = "page" if isinstance(section, PageSection) else "clip"
        run.found(
            judge(
                Code.FILE_MISSING,
                f"section {section.number} plays the {what} {named}, which is not on disk.",
                Location(where=named, file=inputs.relative(path), section=section.number),
            )
        )


def _judge_input(inputs: Inputs, run: Run, path: Path, load: Callable[[], object], *, missing: bool) -> None:
    """One authored file read for this report, whose absence may be a finding and whose refusal is a line."""
    if not path.is_file():
        if missing:
            run.found(
                judge(
                    Code.FILE_MISSING,
                    f"{inputs.relative(path)} is not on disk, so this project speaks nothing.",
                    at(path, inputs.root),
                )
            )
        return
    try:
        load()
    except DeckTalkError as refused:
        where = refused.location
        line = f" Line {where.line}." if where is not None and where.line is not None else ""
        hint = f" {refused.hint}" if refused.hint else ""
        run.note(f"{inputs.relative(path)} will not parse: {refused}{line}{hint}", level=Level.ERROR)


def live_runs(inputs: Inputs, run: Run) -> tuple[LiveRun, ...]:
    """The other run of this project that is writing into the build directory now, when there is one.

    A run is over when it has written its `run.done` line, and a run that was killed never writes
    one, so an open events file alone would report a dead build as live until its file is pruned.
    The run that holds the build directory is therefore the only one called live. This run's own
    file is left out, because a caller asking what is running wants the runs it is not making.
    """
    directory = inputs.workspace.events_dir
    if not directory.is_dir():
        return ()
    mine = inputs.workspace.events_path(run.id).name
    rows: list[LiveRun] = []
    for path in sorted(directory.glob(f"*{EVENTS_SUFFIX}")):
        if path.name == mine:
            continue
        found = _live_run(inputs, run, path)
        if found is not None:
            rows.append(found)
    holder = _holder(inputs) if rows else None
    return tuple(row for row in rows if row.run == holder)


def _holder(inputs: Inputs) -> str | None:
    """The run that holds the build directory now, or None when no run does.

    The owner note names the run that last took the lock, and a run that was killed leaves its note
    behind. The lock is the operating system's own and is let go the moment its holder dies, so the
    note is believed only while the lock cannot be taken.
    """
    workspace = inputs.workspace
    try:
        _, _, named = workspace.owner_path.read_text(encoding="utf-8").strip().partition(" ")
    except (OSError, UnicodeError):
        # silent: no note, or one that is not text, means no run holds the build directory.
        return None
    probe = FileLock(workspace.lock_path, blocking=False)
    try:
        probe.acquire()
    except Timeout:
        # silent: the lock is held, which is the answer this asks for.
        return named
    except OSError:
        # silent: a lock that cannot be opened is held by no run.
        return None
    probe.release()
    return None


def _live_run(inputs: Inputs, run: Run, path: Path) -> LiveRun | None:
    """The run one events file describes, or None when it has closed or cannot be read."""
    lines: list[AnyEvent] = []
    try:
        for raw in path.read_text(encoding="utf-8").splitlines():
            if raw.strip():
                lines.append(LINE.validate_json(raw))
    except (OSError, ValidationError) as refused:
        run.note(f"{inputs.relative(path)} is not a run this version can read ({refused}).", level=Level.WARNING)
        return None
    if not lines or any(line.event == "run.done" for line in lines):
        return None
    # A stage a run opened is the stage it is in until it opens the next one, so the last one it
    # opened is where it is now, whether or not that stage has written its own closing line.
    staged = [line.stage for line in lines if isinstance(line, StageStart)]
    return LiveRun(
        run=lines[0].run,
        events_file=inputs.relative(path),
        started=lines[0].time,
        stage=staged[-1] if staged else None,
    )


def played_takes(inputs: Inputs, states: TakeStates | None) -> set[str] | None:
    """Every take a section plays, or None when the script's own takes cannot be named.

    A take is played when the take index names it, since the film plays that take until narrate runs
    again, or when a section's current text, voice and settings name it, since the next narrate plays
    that one. Both are counted, so no take the film still needs is ever called unplayed. While a voice
    that reads a selected turn has no id, or with no take states read, the script's own takes have no
    digest, so nothing is claimed.
    """
    turns = [one for state in states.values() for one in state.turns] if states is not None else []
    if states is None or not all(inputs.voice_of(one.turn).named for one in turns):
        return None
    named = {one.digest for one in turns if one.digest is not None}
    index = inputs.takes()
    return named | ({row.digest for row in index.sections} if index is not None else set())


def _take_of(name: str) -> str | None:
    """The digest of the voiced take a file in the takes directory belongs to, or None when it is not one.

    A take's audio is its digest and one suffix, and its words file is its digest and `.words.json`,
    so a copy set aside as `.unreadable`, or any file of the author's own, names no take.
    """
    digest, _, rest = name.partition(".")
    if re.fullmatch(TAKE_DIGEST, digest) is None or is_placeholder(digest):
        return None
    return digest if rest == WORDS_SUFFIX.removeprefix(".") or rest.isalnum() else None


def _played_matches(inputs: Inputs, states: TakeStates | None, played: set[str]) -> set[str]:
    """The match of every played take whose voice sent no word times, which names every alignment of it.

    A take's words are its index row's spoken text when the index names it, and its section's otherwise.
    """
    index = inputs.takes()
    spoken = {
        one.digest: one.turn.spoken
        for state in (states or {}).values()
        for one in state.turns
        if one.digest is not None
    }
    spoken |= {row.digest: row.spoken for row in index.sections} if index is not None else {}
    matches: set[str] = set()
    for digest in played & spoken.keys():
        try:
            said = inputs.take_words(digest)
        except (UnreadableCache, UnreadablePaidRecord):
            # silent: a words file that does not read is reported by the section's own row, and times nothing.
            continue
        if isinstance(said, ProviderWords) and not said.timed:
            matches.add(alignment_match(said.audio.blake3, spoken_words(spoken[digest])))
    return matches


def unplayed_takes(inputs: Inputs, states: TakeStates | None) -> UnplayedTakes | None:
    """The takes and aligned words in the takes directory that no section plays, read and never touched.

    Each is a paid record or the measured timing of one, so DeckTalk lists them for their author to
    remove with `git rm` and deletes none of them. Aligned words are played when they time a take a
    section plays, whatever aligner measured them, because with the aligner down an older one's words
    are what the take plays. A file that is not named like a take, such as a damaged copy set aside as
    `.unreadable`, is not a take and is left out.
    """
    played = played_takes(inputs, states)
    if played is None:
        return None
    takes = inputs.workspace.takes
    named = ((path, _take_of(path.name)) for path in sorted(takes.iterdir() if takes.is_dir() else ()))
    pairs = [(path, digest) for path, digest in named if digest is not None and path.is_file()]
    gone = {digest for _path, digest in pairs if digest not in played}
    unplayed = [path for path, digest in pairs if digest in gone]
    aligned_dir = inputs.workspace.aligned_dir
    matches = _played_matches(inputs, states, played)
    aligned = sorted(aligned_dir.glob(f"*{WORDS_SUFFIX}")) if aligned_dir.is_dir() else []
    aligned = [path for path in aligned if path.is_file() and path.name.partition("-")[0] not in matches]
    files = sorted([*unplayed, *aligned])
    return UnplayedTakes(
        directory=inputs.relative(takes),
        takes=len(gone),
        aligned=len(aligned),
        bytes=sum(path.stat().st_size for path in files),
        files=tuple(inputs.relative(path) for path in files),
    )


def _note_estimated(inputs: Inputs, run: Run) -> None:
    """Warn when a voiced take plays estimated words because no aligner timed it, naming every such section.

    The reason and what mends it are narrate's own, told without asking any aligner: each waits on the
    aligner this machine answers for.
    """
    index = inputs.takes()
    numbers: list[int] = []
    for row in index.sections if index is not None else ():
        if row.voiced and row.timed_by is TimedBy.ESTIMATED and row.section not in numbers:
            numbers.append(row.section)
    if not numbers:
        return
    reason = before_narrate(run.machine.aligners)
    run.note(
        f"Section(s) {numbers} play estimated words over a take that came with no word times, and {reason.why}. "
        f"{reason.action(','.join(map(str, numbers)))}",
        level=Level.WARNING,
    )


def status(inputs: Inputs, run: Run) -> StatusResult:
    """Report what is written, what is built, what is stale, and what to do next.

    Nothing is written and only the built film is measured, because how long a film runs is a fact
    about its own bytes and the placements beside it are a record of what a run meant to write.
    """
    judgements(inputs, run)
    states, refused = _states(inputs, run)
    rows = section_rows(inputs, run, states, refused)
    gone = next((state for state in states.values() if state.takes_dir_gone), None) if states is not None else None
    if gone is not None:
        reason = gone.reason
        run.note(
            f"{reason[0].upper()}{reason[1:]}, so no build is named next. "
            "Point [narration] takes_dir at the folder that holds them.",
            level=Level.WARNING,
        )
    _note_estimated(inputs, run)
    film = inputs.workspace.film
    built = film.is_file()
    return run.result(
        StatusResult,
        name=inputs.document.name,
        script=inputs.relative(inputs.script_path),
        cues_file=inputs.relative(inputs.cues_path),
        sections=rows,
        voices=tuple(
            VoiceStatus(
                name=voice.name,
                provider=voice.provider,
                default=voice.name == inputs.default_voice,
                named=voice.named,
                billing=voice.billing,
            )
            for voice in inputs.voices.values()
        ),
        film=inputs.relative(film) if built else None,
        film_seconds=ffmpeg.probe_duration(film) if built else None,
        runs=live_runs(inputs, run),
        unplayed=unplayed_takes(inputs, states),
        next=next_command(inputs, states, stale=any(row.recording_stale for row in rows)),
    )


__all__ = [
    "live_runs",
    "next_command",
    "section_rows",
    "source_of",
    "played_takes",
    "status",
    "unplayed_takes",
]
