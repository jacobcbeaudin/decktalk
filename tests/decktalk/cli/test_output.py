"""What the command line writes: the finding line, the error block, and the tables per result."""

from __future__ import annotations

import io
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import pytest
from inline_snapshot import snapshot
from pydantic import JsonValue
from rich.console import Console

from decktalk.cli import output
from decktalk.errors import ErrorCode, ErrorInfo, InputError
from decktalk.events import Event, Level, RunLog, RunStart, StageDone, StageProgress, StageStart, ToolFetch
from decktalk.findings import Code, Severity
from decktalk.pipeline import Outcome, Stage
from decktalk.results import (
    RESULTS,
    ApiKeyState,
    ConfigGetResult,
    ConfigSetResult,
    ConfigUnsetResult,
    CueCheck,
    DoctorResult,
    ErrorResult,
    InstalledTool,
    KeySource,
    Layer,
    ProviderKey,
    Result,
    Scope,
    ScoreResult,
    SectionStatus,
    SectionTurn,
    SectionWords,
    SettingValue,
    SoundItem,
    SoundKind,
    SoundOutcome,
    StatusResult,
    TakeState,
    VerifyResult,
    Word,
    WordsResult,
)
from support.samples import sample

from .conftest import ANSWERS, finding


def written(render, *args: object) -> str:
    """Whatever one renderer put on its console, as plain text."""
    shown = io.StringIO()
    render(*args, Console(file=shown, width=100, no_color=True))
    return shown.getvalue()


def heard(sink: Callable[[Console], Callable[[Event], None]], *events: Event) -> str:
    """Whatever one stream renderer, opened on a console, put there for these events, as plain text."""
    shown = io.StringIO()
    listen = sink(Console(file=shown, width=100, no_color=True))
    for event in events:
        listen(event)
    return shown.getvalue()


def test_a_finding_line_carries_its_place_its_code_and_its_sentence() -> None:
    line = written(output.finding_lines, (finding(),))
    assert "cues.json:14:" in line
    assert Code.CUE_UNRESOLVED.value in line
    assert "is not spoken in section 2" in line


def test_a_fix_is_printed_under_its_finding_with_its_applicability() -> None:
    line = written(output.finding_lines, (finding(fix=True),))
    assert "fix (safe):" in line


def test_the_count_line_says_how_many_and_how_many_are_fixable() -> None:
    line = written(output.finding_lines, (finding(fix=True), finding(Code.CUE_THIN_CHANGE)))
    assert "Found 2 findings, 1 error." in line
    assert "1 fixable with --fix." in line


def test_one_finding_is_counted_in_the_singular() -> None:
    assert "Found 1 finding, 1 error." in written(output.finding_lines, (finding(),))


def test_the_error_block_carries_the_code_the_sentence_the_hint_and_the_page() -> None:
    info = ErrorInfo.of(InputError("decktalk.toml is not valid TOML.", hint="Fix line 59, then run decktalk status."))
    block = written(output.error_block, info)
    assert block.startswith("error[INPUT]: decktalk.toml is not valid TOML.")
    assert "  hint: Fix line 59, then run decktalk status." in block
    assert f"  docs: {ErrorCode.INPUT.url}" in block


def test_a_warning_is_not_counted_as_an_error() -> None:
    soft = finding(Code.CUE_THIN_CHANGE)
    assert soft.severity is Severity.WARNING
    assert "0 errors" in written(output.finding_lines, (soft,))


@pytest.mark.parametrize("model", sorted(output.RENDERERS, key=lambda model: model.__name__))
def test_every_renderer_is_for_a_published_result_and_writes_what_it_wrote(model) -> None:
    """One of every result, every field filled from its type, held to the whole text a terminal showed."""
    assert model in set(RESULTS.values())
    assert recorded(sample(model, every=True)) == SHOWN[model.__name__]


SHOWN = snapshot(
    {
        "AssembleResult": """\
Built build/film12, 0:13 long.
Loudness 20.2 LUFS against 23.2.
2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "BuildResult": """\
     Stopped at assemble, $19.25, 1 finding
2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "CheckResult": """\
Checking build/judged12.
This run spent $17.25 on 15 characters and about 16 seconds of audio, and up to $18.25 if the provider billed the
requests it never answered, at the rates each stage states.
Storyboard build/storyboard37
2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "ClipResult": """\
Cut build/file13, 17.2 seconds of section 12.
2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "ConfigExplainResult": """\
key10 = value13 (override)
  sentence12
  type type11, default default14, range16
  unit unit15
  hazard hazard42
  decides PAGE_SPOTLIGHT_EMPTY
  docs docs43
2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "ConfigGetResult": """\
key10 = value11 (environment)
2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "ConfigListResult": """\

 Key     Value     Layer         Default
 ─────────────────────────────────────────
 key10   value11   environment   default12

2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "ConfigSetResult": """\
build/file15 set key11 = value12
The environment layer still decides it, at effective16.
2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "ConfigUnsetResult": """\
build/file14 no longer sets keys11.
2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "CueResult": """\

 Section   Cue    Phrase     Seconds
 ───────────────────────────────────
 12        id14   phrase15   16.25

2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "DoctorResult": """\

 Tool     Version     Where
 ─────────────────────────────────
 tool11   version12   build/path13

Python    python15
Platform  platform16
API key   provider17 variable18 missing, read from the environment
2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "InitResult": """\
Wrote build/root12 from the example14 example, 1 file.
Voices voices15 (default)
Next   cd build/root12 && decktalk build --no-spend --set record.programs=run
2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "InstallResult": """\

 Tool     Version     Where
 ─────────────────────────────────
 tool11   version12   build/path13

Cache  build/cache14
2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "NarrateResult": """\

 Section   Take   Characters   Seconds
 ─────────────────────────────────────
 12        kept   17           18.2

This run spent $25.25 on 23 characters, and up to $26.25 if the provider billed the requests it never answered, at
$28.25 per 1,000 characters.
2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "RecordResult": """\

 Section   File           Seconds   Frames   Kept
 ────────────────────────────────────────────────
 12        build/file14   15.2      16       no

2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "ServeResult": """\
Serving url11
2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "ScoreResult": """\

 Item     Kind       Outcome     Seconds
 ───────────────────────────────────────
 name12   ambience   generated   16.2

This run costs $22.25 for the sections that certainly need a take, and up to $23.25 if the takes that could not be
matched to a voice need one too, at the rates each stage states.
2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "StatusResult": """\

 Section   Key     Plays      Voices     Take          Recorded   Assembled   Stale
 ──────────────────────────────────────────────────────────────────────────────────
 14        key15   source17   voices24   placeholder   no         yes         no

Film   build/film28, 0:29 long
Live   run30 writing build/events_file31
Takes  34 takes and 35 aligned words files in build/directory33/ that no section plays (36 bytes). DeckTalk never
deletes from the takes directory, so remove the ones you no longer want with git rm.
Next   next38
2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "StoryboardResult": """\
Wrote build/storyboard12, 1 panel.
2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "VerifyResult": """\
Verifying build/film11, 0:12 long.

 Section   Cue     Spoken   Shown   Offset   Masked
 ──────────────────────────────────────────────────
 23        cue24   25.25    26.25   +27.25   30.2%


 Section   Motion   Landing   Spoken   Shown   Offset
 ────────────────────────────────────────────────────
 31        cue32    depart    33.25    34.25   +35.25

2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
        "WordsResult": """\

 Section 11   Start   End
 ──────────────────────────
 word13       14.25   15.25

2.1:formula: CUE_OFF It lands 340 ms late.
Found 1 finding, 1 error.
""",
    }
)
"""What every renderer writes for the sampled result of its model, keyed by the model's name."""


def test_a_result_with_no_renderer_still_prints_its_findings() -> None:
    assert Code.CUE_UNRESOLVED.value in written(output.render, ErrorResult(ok=False, findings=(finding(),)))


def test_the_plain_lines_renderer_writes_one_line_per_stage_that_ended() -> None:
    said = heard(
        output.Lines,
        _stage_done(),
        _progress(Stage.RECORD, 1, 3),
    )
    assert said.count("\n") == 1
    assert "Record" in said


def test_a_stage_line_says_how_the_stage_ended_when_it_did_not_end_ok() -> None:
    """A pipe gets only these lines, so a failed stage must not read like one that finished."""
    assert "failed" in heard(output.Lines, _stage_done().model_copy(update={"outcome": Outcome.FAILED}))
    assert "ok" not in heard(output.Lines, _stage_done())


def test_the_events_renderer_writes_the_library_s_own_line() -> None:
    assert '"event":"stage.done"' in heard(output.Jsonl, _stage_done())


def test_a_debug_line_is_written_under_verbose_alone() -> None:
    assert heard(partial(output.Notes, verbose=False, quiet=False), _log(Level.DEBUG)) == ""
    assert "a debug line" in heard(partial(output.Notes, verbose=True, quiet=False), _log(Level.DEBUG))


def test_verbose_names_the_module_that_wrote_a_line_and_the_default_does_not() -> None:
    line = _log(Level.INFO).model_copy(update={"source": "media.ffmpeg"})
    assert "media.ffmpeg: a debug line" in heard(partial(output.Notes, verbose=True, quiet=False), line)
    assert "media.ffmpeg" not in heard(partial(output.Notes, verbose=False, quiet=False), line)


def test_a_warning_survives_quiet() -> None:
    assert "a debug line" in heard(partial(output.Notes, verbose=False, quiet=True), _log(Level.WARNING))


def test_a_note_one_command_already_printed_is_not_printed_by_its_second_judgement() -> None:
    """`check --fix` judges twice, and the second judgement says what the first already said."""
    shown = io.StringIO()
    console = Console(file=shown, width=100, no_color=True)
    heard: set[str] = set()
    for _ in range(2):
        output.Notes(console, verbose=False, quiet=False, heard=heard)(_log(Level.INFO))
    assert shown.getvalue().count("a debug line") == 1


def test_the_opening_line_names_the_run_and_its_events_file_once() -> None:
    line = RunStart(event="run.start", time=_now(), seq=0, run="abc", events_file=Path("build/events/abc.jsonl"))
    assert heard(output.Opening, line, line).count("run abc") == 1


def _stage_done() -> StageDone:
    """One stage that ended, which is the moment both stage renderers print."""
    return StageDone(
        event="stage.done", time=_now(), seq=0, run="r", stage=Stage.RECORD, outcome=Outcome.RAN, elapsed_seconds=58.0
    )


def _progress(stage: Stage, done: int, total: int) -> StageProgress:
    """How far one stage has got through its sections."""
    return StageProgress(
        event="stage.progress",
        time=_now(),
        seq=1,
        run="r",
        stage=stage,
        done=done,
        total=total,
        unit="section",
        label="s",
    )


def _log(level: Level) -> RunLog:
    """One line the library would have printed, at the level a test is about."""
    return RunLog(event="run.log", time=_now(), seq=0, run="r", level=level, message="a debug line")


def _now() -> datetime:
    """One instant, which every event carries and no assertion here reads."""
    return datetime.now(UTC)


# What a person reads in a terminal. The snapshot above holds the whole text of every renderer for
# one filled result, and each test below feeds one result or one stream of events that takes a
# branch the filled result does not, and asserts the words that branch writes.


def recorded(result: Result, width: int = 120) -> str:
    """One result as a terminal would show it, read back from a recording console.

    The padding a table pads its cells out with is cut from every line, because a reader never sees
    it and a snapshot would otherwise carry it as escapes.
    """
    console = Console(record=True, width=width, no_color=True, file=io.StringIO())
    output.render(result, console)
    return "\n".join(line.rstrip() for line in console.export_text().splitlines()) + "\n"


def test_the_live_region_shows_each_stage_its_progress_and_its_time() -> None:
    console = Console(record=True, width=100, no_color=True, file=io.StringIO(), force_terminal=True)
    region = output.Region(console)
    region.open()
    region(StageStart(event="stage.start", time=_now(), seq=0, run="r", stage=Stage.NARRATE, index=1, count=6))
    region(_stage_done())
    region(_progress(Stage.ASSEMBLE, 2, 5))
    region.close()
    shown = console.export_text()
    assert "Narrate" in shown
    assert "Record" in shown
    assert "0:58" in shown
    assert "2/5" in shown


CHROMIUM_BYTES = 190_945_690
"""Truth: the 182.1 MiB Playwright's installer states for Chrome for Testing 153 on macOS arm64, in bytes."""


def _fetch(done: int, total: int | None = CHROMIUM_BYTES, tool: str = "chromium") -> ToolFetch:
    """One `tool.fetch` line of a download, as a fetcher's listener mints it."""
    return ToolFetch(event="tool.fetch", time=_now(), seq=0, run="r", tool=tool, bytes=done, total_bytes=total)


def test_a_download_shows_its_size_in_the_unit_a_person_reads() -> None:
    console = Console(record=True, width=100, no_color=True, file=io.StringIO(), force_terminal=True)
    region = output.Region(console)
    region.open()
    region(_fetch(0, 169_000_000, "ffmpeg"))
    region(_fetch(84_500_000, 169_000_000, "ffmpeg"))
    region.close()
    assert "Fetching ffmpeg, 84.5 MB of 169.0 MB" in console.export_text()


def test_a_pipe_hears_a_download_start_its_progress_and_its_end() -> None:
    """A pipe heard nothing while Chromium and ffmpeg arrived, so an agent with a command timeout saw a
    hung build. Now it hears the start with the size, a progress line no oftener than the interval,
    and the end, and a line between two intervals is left out."""
    ticks = iter((0.0, 1.0, output.FETCH_LINE_SECONDS + 1.0, output.FETCH_LINE_SECONDS + 2.0))
    shown = io.StringIO()
    lines = output.Lines(Console(file=shown, width=100, no_color=True), clock=lambda: next(ticks))
    for event in (_fetch(0), _fetch(10_000_000), _fetch(95_500_000), _fetch(CHROMIUM_BYTES)):
        lines(event)
    assert shown.getvalue().splitlines() == [
        "    Fetching chromium, about 190.9 MB",
        "    Fetching chromium, 95.5 MB of 190.9 MB",
        "     Fetched chromium, 190.9 MB",
    ]


def test_a_download_is_started_once_and_its_size_rides_on_its_progress_once_it_is_known() -> None:
    """Nothing invents a size, and nothing starts a download twice: a part Playwright names before it
    states a size opens with its name alone, and the size comes on the first progress line."""
    ticks = iter((0.0, output.FETCH_LINE_SECONDS, output.FETCH_LINE_SECONDS * 2))
    shown = io.StringIO()
    lines = output.Lines(Console(file=shown, width=100, no_color=True), clock=lambda: next(ticks))
    for event in (_fetch(0, None), _fetch(19_090_000), _fetch(CHROMIUM_BYTES)):
        lines(event)
    assert shown.getvalue().splitlines() == [
        "    Fetching chromium",
        "    Fetching chromium, 19.1 MB of 190.9 MB",
        "     Fetched chromium, 190.9 MB",
    ]


def test_a_download_that_starts_over_prints_no_progress_line_of_nothing() -> None:
    """Playwright starts a part over after a timeout, which announces nothing arrived. A real cold run in
    a pipe printed that as `Fetching chromium, 0 bytes` at every retry, which says nothing a reader
    can use, so only a line that counts something is a progress line."""
    ticks = iter(output.FETCH_LINE_SECONDS * step for step in range(4))
    shown = io.StringIO()
    lines = output.Lines(Console(file=shown, width=100, no_color=True), clock=lambda: next(ticks))
    for event in (_fetch(0, None), _fetch(0), _fetch(0, None), _fetch(0, None)):
        lines(event)
    assert shown.getvalue().splitlines() == ["    Fetching chromium"]


def test_a_terminal_keeps_a_downloads_start_and_end_and_lets_its_bar_go() -> None:
    """The bar is transient like every stage row, but the start and the end stay in the scrollback."""
    shown = io.StringIO()
    region = output.Region(Console(file=shown, width=100, no_color=True))
    region.open()
    for event in (_fetch(0), _fetch(95_500_000), _fetch(CHROMIUM_BYTES)):
        region(event)
    region.close()
    assert shown.getvalue().splitlines() == [
        "    Fetching chromium, about 190.9 MB",
        "     Fetched chromium, 190.9 MB",
    ]


def test_a_finished_build_names_its_film_its_price_and_what_it_found() -> None:
    built = ANSWERS["build"].model_copy(update={"film": Path("build/final/demo.mp4"), "findings": (finding(),)})
    said = recorded(built)
    assert "Built build/final/demo.mp4, $0.12, 1 finding" in said
    assert "1 findings" not in said


def test_a_build_that_stopped_says_where_it_stopped() -> None:
    stopped = ANSWERS["build"].model_copy(
        update={"ok": False, "stopped_at": Stage.CUE, "findings": (finding(), finding())}
    )
    said = recorded(stopped)
    assert "Stopped at cue, $0.12, 2 findings" in said
    assert "Built" not in said


def test_verify_prints_a_row_per_measured_cue_with_its_signed_offset() -> None:
    measured = VerifyResult(
        ok=True,
        run="r",
        film=Path("build/final/demo.mp4"),
        film_seconds=64.0,
        cues=(
            CueCheck(section=2, cue="2:chart", spoken=12.4, shown=12.46, offset_seconds=0.06),
            CueCheck(section=2, cue="2:skipped", spoken=13.0),
        ),
        elapsed_seconds=1.0,
    )
    said = recorded(measured)
    assert "Verifying build/final/demo.mp4, 1:04 long." in said
    # The length is written by the clock a caption or a chapter is written by, so an hour reads as one.
    long_film = recorded(measured.model_copy(update={"film_seconds": 3725.0}))
    assert "Verifying build/final/demo.mp4, 1:02:05 long." in long_film
    assert "2:chart" in said
    assert "+0.06" in said
    assert "2:skipped" not in said


def test_a_write_that_a_higher_layer_shadows_says_so() -> None:
    shadowed = ConfigSetResult(
        ok=True,
        written=(Path("decktalk.toml"),),
        key="video.crf",
        value=20,
        previous=None,
        scope=Scope.PROJECT,
        file=Path("decktalk.toml"),
        effective=24,
        layer=Layer.ENVIRONMENT,
        dry_run=False,
    )
    said = recorded(shadowed)
    assert "decktalk.toml set video.crf = 20" in said
    assert "still decides it, at 24" in said


def test_an_unset_names_every_key_the_file_no_longer_sets() -> None:
    gone = ConfigUnsetResult(
        ok=True,
        written=(Path("decktalk.toml"),),
        keys=("video.crf", "video.preset"),
        previous=20,
        effective=18,
        layer=Layer.DEFAULT,
        scope=Scope.PROJECT,
        file=Path("decktalk.toml"),
    )
    assert "decktalk.toml no longer sets video.crf, video.preset." in recorded(gone)


@pytest.mark.parametrize(
    ("value", "shown"), [(True, "true"), (None, "null"), (1.5, "1.5"), (["a", "b"], '["a","b"]'), ("plain", "plain")]
)
def test_a_settings_value_prints_in_the_spelling_config_set_accepts(value: JsonValue, shown: str) -> None:
    got = ConfigGetResult(
        ok=True, setting=SettingValue(key="verify.strict", value=value, default=value, layer=Layer.DEFAULT)
    )
    assert recorded(got) == f"verify.strict = {shown} (default)\n"


def test_the_score_states_its_price_in_the_one_money_sentence() -> None:
    """A price has one sentence, which tells what a run certainly spends from its ceiling."""
    result = sample(ScoreResult, every=True)
    assert result.cost.sentence in recorded(result, width=len(result.cost.sentence))


def test_a_length_not_known_yet_is_said_rather_than_printed_as_zero() -> None:
    """A planned sound has no length before it is bought, and null is not 0.0 seconds."""
    planned = SoundItem(name="tick", kind=SoundKind.EFFECT, outcome=SoundOutcome.PLANNED, prompt="a tick")
    result = sample(ScoreResult, every=True).model_copy(update={"items": (planned,)})
    said = recorded(result, width=200)
    (row,) = [line for line in said.splitlines() if "tick" in line]
    assert row.split()[-2:] == ["not", "yet"], said


def test_a_stale_take_shows_its_section_as_stale() -> None:
    """A take whose inputs moved marks the Stale column as a recording that moved does."""
    result = sample(StatusResult, every=True)
    row = result.sections[0].model_copy(update={"take_state": TakeState.STALE, "recording_stale": False})
    said = recorded(result.model_copy(update={"sections": (row,)}), width=200)
    (line,) = [line for line in said.splitlines() if line.split()[:1] == [str(row.section)]]
    assert line.split()[-1] == "yes", said


# ---- voices and turns ----------------------------------------------------------------------------


def test_the_status_table_names_the_voices_of_each_section() -> None:
    section = sample(SectionStatus).model_copy(update={"voices": ("narrator", "guest")})
    shown = recorded(sample(StatusResult).model_copy(update={"sections": (section,)}))
    assert "Voices" in shown
    assert "narrator, guest" in shown


def test_the_words_of_a_dialogue_are_headed_by_each_turn_and_its_voice() -> None:
    said = (Word(word="Hello", start=0.0, end=0.4), Word(word="Again", start=1.0, end=1.4))
    turns = (
        SectionTurn(turn=1, voice="narrator", estimated=False, word_count=1),
        SectionTurn(turn=2, voice="guest", estimated=False, word_count=1),
    )
    section = SectionWords(section=3, key="03", estimated=False, words=said, turns=turns)
    shown = recorded(sample(WordsResult).model_copy(update={"sections": (section,)}))
    assert "Section 3, turn 1, narrator" in shown
    assert "Section 3, turn 2, guest" in shown
    one = SectionWords(section=1, key="01", estimated=False, words=said[:1], turns=turns[:1])
    alone = recorded(sample(WordsResult).model_copy(update={"sections": (one,)}))
    assert "Section 1   Start" in alone
    assert "turn" not in alone


def test_doctor_says_one_line_per_key() -> None:
    keys = (ProviderKey(provider="elevenlabs", variable="ELEVENLABS_API_KEY", state=ApiKeyState.MISSING),)
    shown = recorded(sample(DoctorResult).model_copy(update={"api_keys": keys}))
    assert "API key   elevenlabs ELEVENLABS_API_KEY missing\n" in shown


def test_doctor_says_where_a_run_would_read_a_key_it_found() -> None:
    held = ProviderKey(
        provider="elevenlabs", variable="ELEVENLABS_API_KEY", state=ApiKeyState.SET, source=KeySource.DOTENV
    )
    shown = recorded(sample(DoctorResult).model_copy(update={"api_keys": (held,)}))
    assert "API key   elevenlabs ELEVENLABS_API_KEY set, read from the project's .env" in shown


# ---- a table in a pipe ---------------------------------------------------------------------------

PIPE_WIDTH = 80
"""The width rich gives a stream that is not a terminal, which is what a pipe and an agent read."""

COLUMNS = "COLUMNS"
"""The variable a caller sets to choose the line width, which rich reads and a pipe then keeps."""

LONG_PATH = "/Users/someone/Library/Caches/decktalk/tools/chromium-headless-shell/mac-arm64/chrome-headless-shell"
"""A cell wider than a pipe's whole line, which is where a table used to cut its cells with an ellipsis."""


LONG_SCENE = "deck/index.html#a-scene-whose-name-runs-long"
"""A status cell that, beside the seven other columns, does not fit a pipe's line either."""


def _long_tables() -> list[tuple[Result, str]]:
    """A doctor and a status whose tables are wider than a pipe, each with the cell that overflows."""
    tool = InstalledTool(tool="chromium", version="140.0.7339.16", path=Path(LONG_PATH))
    doctor = sample(DoctorResult).model_copy(update={"tools": (tool,)})
    section = sample(SectionStatus).model_copy(update={"source": LONG_SCENE, "voices": ("narrator", "guest")})
    status = sample(StatusResult).model_copy(update={"sections": (section,)})
    return [(doctor, LONG_PATH), (status, LONG_SCENE)]


@pytest.mark.parametrize(("result", "whole"), _long_tables(), ids=["doctor", "status"])
def test_a_table_in_a_pipe_prints_every_cell_whole(result: Result, whole: str, monkeypatch) -> None:
    """An agent reading plain output needs the whole path and the whole scene, so a pipe never cuts a cell."""
    monkeypatch.delenv(COLUMNS, raising=False)
    console = Console(record=True, width=PIPE_WIDTH, no_color=True, file=io.StringIO(), force_terminal=False)
    output.render(result, console)
    shown = console.export_text()
    assert "\u2026" not in shown
    assert whole in shown


@pytest.mark.parametrize(("result", "whole"), _long_tables(), ids=["doctor", "status"])
def test_a_table_in_a_pipe_keeps_the_width_its_caller_set(result: Result, whole: str, monkeypatch) -> None:
    """A caller that sets COLUMNS chose the line width, as the docs samples do, so the table fits it."""
    monkeypatch.setenv(COLUMNS, str(PIPE_WIDTH))
    console = Console(record=True, no_color=True, file=io.StringIO(), force_terminal=False)
    output.render(result, console)
    shown = console.export_text()
    assert all(len(line) <= PIPE_WIDTH for line in shown.splitlines())
    assert whole not in shown


@pytest.mark.parametrize(("result", "whole"), _long_tables(), ids=["doctor", "status"])
def test_a_table_on_a_terminal_still_fits_the_terminal(result: Result, whole: str) -> None:
    """A person's terminal keeps its width, so a cell too wide for it is cut there as it always was."""
    console = Console(record=True, width=PIPE_WIDTH, no_color=True, file=io.StringIO(), force_terminal=True)
    output.render(result, console)
    shown = console.export_text()
    assert all(len(line) <= PIPE_WIDTH for line in shown.splitlines())
    assert whole not in shown
