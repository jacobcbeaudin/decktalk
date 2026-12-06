"""The stage that buys the music, the ambience bed and the effects a project describes.

Every request here is money, so what these tests hold is the gate and the ledger: a run that nobody
approved buys nothing, a request that has not moved is not sent again, every file lands under the
workspace, and the record of what was bought is written after every paid call.

The service is a fake sound provider, handed to the stage at `client_for` or stood in where the
adapter is built, so the requests a run would send are read here rather than sent.
"""

from __future__ import annotations

import inspect
import shutil
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from decktalk.errors import ApprovalRequired, Cancelled, ErrorCode, InputError, ProviderError, ToolError
from decktalk.events import CostPriced, Event, SoundCharged, StageProgress, Unit
from decktalk.findings import Code, Severity
from decktalk.inputs import Inputs
from decktalk.inputs.workspace import LEDGER_FILE
from decktalk.media import audio, ffmpeg
from decktalk.pipeline import Stage
from decktalk.results import CostState, ScoreResult, SoundKind, SoundOutcome, up_to_the_cent
from decktalk.speech.sound import SoundContext, SoundRequest
from decktalk.stages import score as stage
from decktalk.stages.score import ledger as ledger_module
from decktalk.stages.score import score
from decktalk.stages.score.ledger import Ledger
from support.fakes import stand_in_sounds
from support.git import committed_clone, git
from support.projects import write_project
from support.runs import a_run

TOML = """
[project]
name = "demo"

[[section]]
number = 1
page = "deck/index.html"
scene = "1"
with_ambience = true

[[section]]
number = 2
page = "deck/index.html"
scene = "2"

[mix]
music = "build/score/music.mp3"

[[mix.effect]]
file = "score/chime.mp3"
section = 1
cue = "1.1:open"

[score.ambience]
prompt = "a quiet room"

[score.effects.chime]
prompt = "a bright chime"

[score.music]
prompt = "warm strings"
duration_seconds = 30
"""

NOTHING_TOML = """
[project]
name = "demo"

[[section]]
number = 1
page = "deck/index.html"
scene = "1"
"""


@dataclass
class FakeService:
    """A sound provider, with every request it was sent and the bytes it answered with."""

    name: str = "house"
    sounds: list[SoundRequest] = field(default_factory=list)
    music_requests: list[SoundRequest] = field(default_factory=list)
    answer: bytes = b"audio"

    def effect(self, request: SoundRequest, *, output_format: str) -> bytes:  # noqa: ARG002
        self.sounds.append(request)
        return self.answer

    def music(self, request: SoundRequest, *, output_format: str) -> bytes:  # noqa: ARG002
        self.music_requests.append(request)
        return self.answer


def an_inputs(root: Path, toml: str = TOML) -> Inputs:
    root.mkdir(parents=True, exist_ok=True)
    write_project(root, toml)
    return Inputs.load(root, environ={})


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> FakeService:
    """The sound service faked at the one seam the stage builds it through."""
    fake = FakeService()
    monkeypatch.setattr(stage, "client_for", lambda _run, _inputs: fake)
    return fake


@pytest.fixture
def joined(monkeypatch: pytest.MonkeyPatch) -> list[tuple[list[Path], Path]]:
    """Every crossfade join the stage asked for, with the file it wrote in place of ffmpeg's."""
    calls: list[tuple[list[Path], Path]] = []

    def join(parts: list[Path], out: Path, **_kwargs: object) -> None:
        calls.append((list(parts), out))
        out.write_bytes(b"joined")

    monkeypatch.setattr(audio, "crossfade_join", join)
    return calls


# ---- what the run plans -----------------------------------------------------------------------


def test_a_project_with_no_score_generates_nothing_and_says_so(tmp_path: Path) -> None:
    inputs = an_inputs(tmp_path, NOTHING_TOML)
    run = a_run(tmp_path)
    said: list[Event] = []
    run.machine.events.subscribe(said.append)
    result = score(inputs, run)
    assert result.items == ()
    assert result.cost.characters == 0
    assert any("nothing to generate" in getattr(line, "message", "") for line in said)


def test_the_items_are_the_ambience_the_effects_and_the_music_in_the_order_the_table_declares_them(
    tmp_path: Path,
) -> None:
    result = score(an_inputs(tmp_path), a_run(tmp_path))
    assert [(item.name, item.kind) for item in result.items] == [
        ("ambience", SoundKind.AMBIENCE),
        ("chime", SoundKind.EFFECT),
        ("music", SoundKind.MUSIC),
    ]


def test_a_run_nobody_approved_plans_every_item_and_writes_nothing(tmp_path: Path) -> None:
    inputs = an_inputs(tmp_path)
    result = score(inputs, a_run(tmp_path))
    assert {item.outcome for item in result.items} == {SoundOutcome.PLANNED}
    assert result.written == ()
    assert not (inputs.workspace.ledger_path).exists()


def test_an_item_that_is_only_planned_and_has_no_audio_is_an_unbought_sound_that_plays_silence(
    tmp_path: Path,
) -> None:
    """An unbought sound is the author's choice not to spend yet, so it warns and never fails the film."""
    result = score(an_inputs(tmp_path), a_run(tmp_path))
    assert {found.code for found in result.findings} == {Code.SOUND_MISSING}
    assert Code.SOUND_MISSING.severity is Severity.WARNING
    assert result.ok
    first = result.findings[0]
    assert first.location.where == "ambience"
    assert first.location.file == Path("score/ambience.mp3")
    assert "25 seconds of audio" in first.message


RATED = (
    TOML.replace(
        "[score.ambience]\n",
        "[score.ambience]\ndollars_per_minute = 0.6\n",
    )
    .replace(
        "[score.effects.chime]",
        "[score.effects]\ndollars_per_minute = 1.2\n\n[score.effects.chime]",
    )
    .replace(
        "duration_seconds = 30\n",
        "duration_seconds = 30\ndollars_per_minute = 0.3\n",
    )
)
"""The test project with a rate stated for each kind: 60 cents, $1.20 and 30 cents a minute."""

EFFECT = """
[project]
name = "demo"

[[section]]
number = 1
page = "deck/index.html"
scene = "1"

[score.effects]
dollars_per_minute = 0.12

[score.effects.whoosh]
prompt = "a whoosh"
duration_seconds = 10
"""
"""One ten-second effect at twelve cents a minute, which is two cents."""


def test_a_cap_of_nothing_refuses_a_sound_that_costs_under_a_cent(tmp_path: Path, service: FakeService) -> None:
    """Two seconds at twelve cents a minute is $0.004, which rounds up to a cent, so a cap of nothing refuses it."""
    inputs = an_inputs(tmp_path, EFFECT.replace("duration_seconds = 10", "duration_seconds = 2"))
    priced = stage.price(inputs)
    assert priced.dollars == priced.ceiling_dollars == 0.01
    with pytest.raises(ApprovalRequired):
        score(inputs, a_run(tmp_path, spend=True, max_cost=0.0))
    assert service.sounds == []


def test_a_cap_over_a_rate_nobody_stated_names_that_rates_key(tmp_path: Path) -> None:
    unstated = RATED.replace("duration_seconds = 30\ndollars_per_minute = 0.3\n", "duration_seconds = 30\n")
    with pytest.raises(ApprovalRequired) as refused:
        score(an_inputs(tmp_path, unstated), a_run(tmp_path, spend=True, max_cost=5.0))
    assert "score.music.dollars_per_minute" in (refused.value.hint or "")


@pytest.mark.usefixtures("fake_ffmpeg")
def test_sound_is_asked_for_in_its_own_format(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The format is the score's own key, so a take's format moving never changes what a sound is sent."""
    formats: list[str] = []

    @dataclass
    class Formats(FakeService):
        def effect(self, request: SoundRequest, *, output_format: str) -> bytes:
            formats.append(output_format)
            return super().effect(request, output_format=output_format)

    toml = EFFECT.replace("[score.effects]\n", '[score]\noutput_format = "mp3_22050_32"\n\n[score.effects]\n')
    toml = toml.replace("[project]", '[elevenlabs]\noutput_format = "mp3_44100_192"\n\n[project]', 1)
    fake = Formats()
    sounds = stand_in_sounds(monkeypatch)
    sounds["elevenlabs"] = lambda _context: fake
    score(an_inputs(tmp_path, toml), a_run(tmp_path, spend=True))
    assert formats == ["mp3_22050_32"]


def test_a_format_written_under_narration_is_pointed_at_a_table_that_reads_it(tmp_path: Path) -> None:
    """Read in silence, a take format under `[narration]` would leave every take at the voice's default."""
    toml = EFFECT.replace("[project]", '[narration]\noutput_format = "mp3_22050_32"\n\n[project]', 1)
    inputs = an_inputs(tmp_path, toml)
    assert any(
        "[narration]: ignoring unknown key 'output_format' (did you mean '" in note and ".output_format'?)" in note
        for note in inputs.notes
    ), inputs.notes


@pytest.mark.parametrize("token", ["pcm_44100", "ulaw_8000", "mp3_44100_128&x=y"])
def test_a_sound_format_the_film_cannot_read_is_refused_at_load(tmp_path: Path, token: str) -> None:
    """Every bought file is named and read as an mp3, so another format would be paid for and never played."""
    toml = EFFECT.replace("[score.effects]\n", f'[score]\noutput_format = "{token}"\n\n[score.effects]\n')
    with pytest.raises(InputError, match="score.output_format"):
        an_inputs(tmp_path, toml)


# ---- what the run buys ------------------------------------------------------------------------


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_a_paid_run_buys_every_item_and_writes_it_under_the_workspace(tmp_path: Path, service: FakeService) -> None:
    inputs = an_inputs(tmp_path)
    result = score(inputs, a_run(tmp_path, spend=True))
    assert {item.outcome for item in result.items} == {SoundOutcome.GENERATED}
    assert len(service.sounds) == 2
    assert len(service.music_requests) == 1
    assert (inputs.workspace.score_dir / "ambience.mp3").is_file()
    assert (inputs.workspace.score_dir / "chime.mp3").is_file()
    assert Path("score/ledger.json") in result.written


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_a_run_that_may_not_spend_buys_no_sound_whatever_sound_costs(tmp_path: Path, service: FakeService) -> None:
    """Only the run's own spend lets it buy, so a sound somebody stated is free is still not bought without it."""
    free = RATED.replace("0.6", "0").replace("1.2", "0").replace("0.3", "0")
    result = score(an_inputs(tmp_path, free), a_run(tmp_path))
    assert {item.outcome for item in result.items} == {SoundOutcome.PLANNED}
    assert service.sounds == []


def test_a_price_opens_no_run_and_builds_no_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(_run: object, _inputs: Inputs) -> None:
        raise AssertionError("pricing built the sound service")

    monkeypatch.setattr(stage, "client_for", refuse)
    inputs = an_inputs(tmp_path)
    priced = stage.price(inputs)
    assert priced.buys
    assert priced.sections == (1, 2)
    assert not inputs.workspace.score_dir.exists()


@pytest.mark.usefixtures("fake_ffmpeg", "joined", "service")
def test_a_run_with_nothing_left_to_buy_covers_no_section(tmp_path: Path) -> None:
    """A price that covers no section is how a caller learns the run has nothing to ask about."""
    inputs = an_inputs(tmp_path)
    assert score(inputs, a_run(tmp_path)).cost.buys
    score(inputs, a_run(tmp_path, spend=True))
    assert not stage.price(inputs).buys


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_the_ambience_request_asks_for_audio_that_meets_its_own_end(tmp_path: Path, service: FakeService) -> None:
    score(an_inputs(tmp_path), a_run(tmp_path, spend=True))
    assert (service.sounds[0].kind, service.sounds[0].loop) == (SoundKind.AMBIENCE, True)
    assert service.sounds[1].loop is False


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_a_second_run_keeps_every_item_whose_request_has_not_moved(tmp_path: Path, service: FakeService) -> None:
    inputs = an_inputs(tmp_path)
    score(inputs, a_run(tmp_path, spend=True))
    sent = len(service.sounds) + len(service.music_requests)
    again = score(inputs, a_run(tmp_path, spend=True))
    assert {item.outcome for item in again.items} == {SoundOutcome.KEPT}
    assert len(service.sounds) + len(service.music_requests) == sent


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_an_item_whose_prompt_moved_is_bought_again_and_the_rest_are_kept(tmp_path: Path, service: FakeService) -> None:
    inputs = an_inputs(tmp_path)
    score(inputs, a_run(tmp_path, spend=True))
    service.sounds.clear()
    moved = an_inputs(tmp_path, TOML.replace("a bright chime", "a dull chime"))
    again = score(moved, a_run(tmp_path, spend=True))
    outcomes = {item.name: item.outcome for item in again.items}
    assert outcomes["chime"] is SoundOutcome.GENERATED
    assert outcomes["ambience"] is SoundOutcome.KEPT
    assert [request.prompt for request in service.sounds] == ["a dull chime"]


def test_the_stage_takes_no_force_because_every_item_it_makes_is_bought() -> None:
    """`force` never spends, and every item this stage makes is bought, so it has nothing free to redo.

    A `force` here could only buy again what the ledger holds, which is how `build --force` once
    bought every sound of a project again unasked. `replace_score` is the one flag that does.
    """
    assert "force" not in inspect.signature(score).parameters
    assert "force" not in inspect.signature(stage.price).parameters


@pytest.mark.usefixtures("fake_ffmpeg")
def test_replace_score_with_spend_buys_every_held_item_and_every_music_part_again(
    tmp_path: Path, service: FakeService, joined: list[tuple[list[Path], Path]]
) -> None:
    toml = TOML.replace("duration_seconds = 30", "duration_seconds = 600")
    inputs = an_inputs(tmp_path, toml)
    score(inputs, a_run(tmp_path, spend=True))
    sounds, parts = len(service.sounds), len(service.music_requests)
    priced = stage.price(inputs, replace_score=True)
    again = score(inputs, a_run(tmp_path, spend=True), replace_score=True)
    assert {item.outcome for item in again.items} == {SoundOutcome.GENERATED}
    assert (len(service.sounds), len(service.music_requests)) == (2 * sounds, 2 * parts)
    assert priced.seconds == again.cost.seconds
    assert len(joined) == 2


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_replace_score_without_spend_buys_nothing_and_keeps_every_held_item(
    tmp_path: Path, service: FakeService
) -> None:
    """Without spend there is nothing to replace a bought sound with, so the one on disk keeps playing."""
    inputs = an_inputs(tmp_path)
    score(inputs, a_run(tmp_path, spend=True))
    sent = len(service.sounds) + len(service.music_requests)
    again = score(inputs, a_run(tmp_path), replace_score=True)
    assert {item.outcome for item in again.items} == {SoundOutcome.KEPT}
    assert len(service.sounds) + len(service.music_requests) == sent
    assert again.findings == ()


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_the_ledger_records_what_each_item_was_bought_with(tmp_path: Path, service: FakeService) -> None:
    inputs = an_inputs(tmp_path)
    score(inputs, a_run(tmp_path, spend=True))
    ledger = Ledger.read(inputs.workspace.ledger_path)
    assert ledger is not None
    assert {row.name for row in ledger.items} == {"ambience", "chime", "music"}
    chime = ledger.of("chime")
    assert chime is not None and "a bright chime" in chime.request
    assert service.sounds


@pytest.mark.usefixtures("fake_ffmpeg")
def test_the_music_is_asked_for_in_chunks_and_joined_into_one_bed(
    tmp_path: Path, service: FakeService, joined: list[tuple[list[Path], Path]]
) -> None:
    """The service writes at most one chunk in an answer, so a longer bed is bought in parts."""
    toml = TOML.replace("duration_seconds = 30", "duration_seconds = 600")
    inputs = an_inputs(tmp_path, toml)
    score(inputs, a_run(tmp_path, spend=True))
    assert len(service.music_requests) > 1
    parts, out = joined[0]
    assert len(parts) == len(service.music_requests)
    assert out == inputs.workspace.joined_music


@pytest.mark.usefixtures("fake_ffmpeg")
def test_a_music_part_that_was_already_bought_is_not_bought_again(
    tmp_path: Path, service: FakeService, joined: list[tuple[list[Path], Path]]
) -> None:
    toml = TOML.replace("duration_seconds = 30", "duration_seconds = 600")
    inputs = an_inputs(tmp_path, toml)
    score(inputs, a_run(tmp_path, spend=True))
    sent = len(service.music_requests)
    (inputs.workspace.joined_music).unlink()
    score(inputs, a_run(tmp_path, spend=True))
    assert len(service.music_requests) == sent
    assert len(joined) == 2


LONG_MUSIC = RATED.replace("duration_seconds = 30", "duration_seconds = 600")
"""The rated project with ten minutes of music, which is bought in two parts of 300 seconds at 30 cents a minute."""


@dataclass
class RefusesTheSecondPart(FakeService):
    """A sound service that answers the first music part and refuses every one after it."""

    def music(self, request: SoundRequest, *, output_format: str) -> bytes:
        if self.music_requests:
            raise ProviderError("the service refused the second part", reached=True)
        return super().music(request, output_format=output_format)


def half_bought(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Inputs:
    """The long music project after a paid run that bought the first music part and was refused the second."""
    inputs = an_inputs(tmp_path, LONG_MUSIC)
    refusing = RefusesTheSecondPart()
    monkeypatch.setattr(stage, "client_for", lambda _run, _inputs: refusing)
    with pytest.raises(ProviderError):
        score(inputs, a_run(tmp_path, spend=True))
    return inputs


def music_of(inputs: Inputs) -> stage.Planned:
    """The music item the project plans, whose parts are where its bought audio is kept."""
    return next(item for item in stage.plan_items(inputs) if item.kind is SoundKind.MUSIC)


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_a_half_bought_piece_of_music_is_priced_and_charged_at_the_part_still_to_buy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The part bought before is kept, so a run is priced, warned and charged for the part it still lacks."""
    inputs = half_bought(tmp_path, monkeypatch)
    priced = stage.price(inputs)
    assert (priced.seconds, priced.dollars, priced.ceiling_dollars) == (300.0, 1.5, 1.5)
    unpaid = score(inputs, a_run(tmp_path))
    [missing] = [found for found in unpaid.findings if found.location.where == "music"]
    assert missing.code is Code.SOUND_MISSING
    assert "asks for 300 seconds of audio" in missing.message
    plain = FakeService()
    monkeypatch.setattr(stage, "client_for", lambda _run, _inputs: plain)
    paid = score(inputs, a_run(tmp_path, spend=True))
    assert len(plain.music_requests) == 1
    assert (paid.cost.seconds, paid.cost.dollars, paid.cost.ceiling_dollars) == (300.0, 1.5, 1.5)


def gone_once_priced(monkeypatch: pytest.MonkeyPatch, part: Path) -> FakeService:
    """A service the stage builds once the run is approved, which is when this part goes missing from the disk."""
    plain = FakeService()

    def client(_run: object, _inputs: object) -> FakeService:
        part.unlink()
        return plain

    monkeypatch.setattr(stage, "client_for", client)
    return plain


@pytest.mark.usefixtures("fake_ffmpeg")
def test_a_music_part_gone_after_the_run_was_priced_is_never_bought_unpriced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, joined: list[tuple[list[Path], Path]]
) -> None:
    """The run was approved for the second part alone, so the first, kept when it was priced, waits for the next run."""
    inputs = half_bought(tmp_path, monkeypatch)
    first = music_of(inputs).parts[0]
    plain = gone_once_priced(monkeypatch, first)
    older = inputs.workspace.joined_music
    older.parent.mkdir(parents=True)
    older.write_bytes(b"an older join")
    lines: list[Event] = []
    result = score(inputs, a_run(tmp_path, spend=True, lines=lines))
    assert not older.exists(), "an older piece would play a join the project no longer asks for"
    assert len(plain.music_requests) == 1
    assert [line.seconds for line in lines if isinstance(line, SoundCharged)] == [300.0]
    assert result.cost.dollars == 1.5
    [music] = [item for item in result.items if item.kind is SoundKind.MUSIC]
    assert music.outcome is SoundOutcome.PLANNED and music.file is None
    assert joined == []
    ledger = Ledger.read(inputs.workspace.ledger_path)
    assert ledger is not None
    row = ledger.of("music")
    assert row is not None and row.digest == ledger_module.UNFINISHED_DIGEST
    [missing] = [found for found in result.findings if found.code is Code.SOUND_MISSING]
    assert missing.message == (
        f"the music is not whole, because {first.name} was kept when this run was priced and is gone now, so this "
        "run did not buy it unpriced. Buying it with `decktalk score --spend` asks for 300 seconds of audio."
    )
    again = FakeService()
    monkeypatch.setattr(stage, "client_for", lambda _run, _inputs: again)
    score(inputs, a_run(tmp_path, spend=True))
    assert len(again.music_requests) == 1
    assert (again.music_requests[0].part, again.music_requests[0].parts) == (1, 2)
    assert len(joined) == 1


def refusing_client(_run: object, _inputs: object) -> FakeService:
    raise AssertionError("a run that buys nothing builds no client")


@pytest.mark.usefixtures("fake_ffmpeg")
@pytest.mark.parametrize("spend", [False, True])
def test_a_crossfade_edit_joins_the_held_parts_again_and_asks_for_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, joined: list[tuple[list[Path], Path]], spend: bool
) -> None:
    """Only the join moved, so the piece is joined again with no leave to spend, no key and no older join left."""
    inputs = an_inputs(tmp_path, LONG_MUSIC)
    monkeypatch.setattr(stage, "client_for", lambda _run, _inputs: FakeService())
    score(inputs, a_run(tmp_path, spend=True))
    edited = an_inputs(tmp_path, LONG_MUSIC.replace("[score.music]\n", "[score.music]\ncrossfade_seconds = 4\n"))
    monkeypatch.setattr(stage, "client_for", refusing_client)
    lines: list[Event] = []
    result = score(edited, a_run(tmp_path, spend=spend, lines=lines))
    assert not [line for line in lines if isinstance(line, CostPriced)]
    assert [out for _parts, out in joined] == [edited.workspace.joined_music] * 2
    [music] = [item for item in result.items if item.kind is SoundKind.MUSIC]
    assert music.outcome is SoundOutcome.KEPT
    assert not result.findings
    ledger = Ledger.read(edited.workspace.ledger_path)
    assert ledger is not None
    row = ledger.of("music")
    assert row is not None and row.digest == music_of(edited).digest
    score(edited, a_run(tmp_path))
    assert len(joined) == 2


THREE_PARTS = RATED.replace("duration_seconds = 30", "duration_seconds = 900")
"""The rated project with fifteen minutes of music, which is bought in three parts of 300 seconds."""


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_a_part_that_fails_to_buy_never_makes_the_ledger_forget_a_later_part_it_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second part is gone and its request is refused, so the third, still on disk, is not bought again."""
    inputs = an_inputs(tmp_path, THREE_PARTS)
    monkeypatch.setattr(stage, "client_for", lambda _run, _inputs: FakeService())
    score(inputs, a_run(tmp_path, spend=True))
    music_of(inputs).parts[1].unlink()
    refusing = RefusesTheSecondPart(music_requests=[SoundRequest(SoundKind.MUSIC, "sent before", 1.0, "m")])
    monkeypatch.setattr(stage, "client_for", lambda _run, _inputs: refusing)
    with pytest.raises(ProviderError):
        score(inputs, a_run(tmp_path, spend=True))
    assert stage.price(inputs).seconds == 300.0


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_a_music_part_still_to_buy_is_listed_as_unfinished_beside_the_ones_bought(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inputs = half_bought(tmp_path, monkeypatch)
    ledger = Ledger.read(inputs.workspace.ledger_path)
    assert ledger is not None
    row = ledger.of("music")
    assert row is not None
    first, second = row.parts
    assert first and second == ledger_module.UNFINISHED_DIGEST


# ---- where the score is kept --------------------------------------------------------------------


def files_under(directory: Path) -> dict[str, tuple[bytes, int]]:
    """Every file under one directory, by its relative path, with its bytes and the time it was last written."""
    found = (path for path in directory.rglob("*") if path.is_file())
    return {path.relative_to(directory).as_posix(): (path.read_bytes(), path.stat().st_mtime_ns) for path in found}


@pytest.mark.usefixtures("fake_ffmpeg")
def test_bought_audio_and_the_ledger_are_kept_in_the_score_directory_by_item_name(
    tmp_path: Path, service: FakeService, joined: list[tuple[list[Path], Path]]
) -> None:
    """`rm -rf build` is free, so a bought sound never lands there, with no setting to remember."""
    toml = TOML.replace("duration_seconds = 30", "duration_seconds = 600")
    inputs = an_inputs(tmp_path, toml)
    result = score(inputs, a_run(tmp_path, spend=True))
    assert inputs.settings.score.dir == "score"
    parts = [f"music-part{index + 1}.mp3" for index in range(len(service.music_requests))]
    assert sorted(files_under(tmp_path / "score")) == sorted(["ambience.mp3", "chime.mp3", LEDGER_FILE, *parts])
    assert Path("score") / LEDGER_FILE in result.written
    [(joined_parts, out)] = joined
    assert joined_parts == [tmp_path / "score" / part for part in parts]
    assert out == inputs.workspace.build / "score" / "music.mp3", "the joined music is a cache, made again for free"
    assert [name for name in files_under(inputs.workspace.build) if name.startswith("score/")] == ["score/music.mp3"]


@pytest.mark.usefixtures("fake_ffmpeg")
def test_a_run_after_the_build_directory_is_deleted_buys_no_sound_again(
    tmp_path: Path, service: FakeService, joined: list[tuple[list[Path], Path]]
) -> None:
    """The ledger and the audio survive in the score directory, so only the free join is made again."""
    inputs = an_inputs(tmp_path)
    score(inputs, a_run(tmp_path, spend=True))
    sent = (len(service.sounds), len(service.music_requests))
    shutil.rmtree(inputs.workspace.build)
    again = score(Inputs.load(tmp_path, environ={}), a_run(tmp_path, spend=True))
    assert (len(service.sounds), len(service.music_requests)) == sent
    assert {item.outcome for item in again.items} == {SoundOutcome.KEPT}
    assert again.cost.seconds == 0 and again.findings == ()
    assert len(joined) == 2 and joined[-1][1].is_file()


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_a_run_that_may_not_spend_never_writes_the_score_directory(tmp_path: Path, service: FakeService) -> None:
    """A run without spend reads the paid records and never writes one, whether it has any or not."""
    fresh = an_inputs(tmp_path / "fresh")
    score(fresh, a_run(tmp_path / "fresh"))
    assert not (tmp_path / "fresh" / "score").exists()
    inputs = an_inputs(tmp_path / "bought")
    score(inputs, a_run(tmp_path / "bought", spend=True))
    sent = len(service.sounds) + len(service.music_requests)
    kept = files_under(tmp_path / "bought" / "score")
    shutil.rmtree(inputs.workspace.build)
    played = score(inputs, a_run(tmp_path / "bought"))
    assert files_under(tmp_path / "bought" / "score") == kept
    assert {item.outcome for item in played.items} == {SoundOutcome.KEPT} and played.findings == ()
    assert len(service.sounds) + len(service.music_requests) == sent


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_a_run_that_does_not_spend_leaves_a_checkout_that_commits_its_score_clean(
    tmp_path: Path, service: FakeService
) -> None:
    """The Action's case: the score is committed, so playing it buys nothing and changes no tracked file."""
    bought = an_inputs(tmp_path / "bought")
    score(bought, a_run(tmp_path / "bought", spend=True))
    sent = len(service.sounds) + len(service.music_requests)
    clone = committed_clone(bought.root, tmp_path / "clone")
    fresh = Inputs.load(clone, environ={})
    played = score(fresh, a_run(clone))
    assert git(clone, "status", "--porcelain") == ""
    assert {item.outcome for item in played.items} == {SoundOutcome.KEPT}
    assert len(service.sounds) + len(service.music_requests) == sent


@pytest.mark.parametrize("named", ["", "/tmp/score", "../score", "."])
def test_a_score_dir_outside_the_project_or_empty_is_refused_at_load(tmp_path: Path, named: str) -> None:
    """A bought sound must land in a folder the project keeps, which only a directory inside it is."""
    toml = TOML.replace("[score.ambience]", f'[score]\ndir = "{named}"\n\n[score.ambience]')
    with pytest.raises(InputError, match=r"score\.dir|\[score\] dir"):
        an_inputs(tmp_path / "proj", toml)


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_replace_score_overwrites_each_bought_file_in_place(tmp_path: Path, service: FakeService) -> None:
    """A sound is named by its item, so buying it again writes over the one file the project commits."""
    inputs = an_inputs(tmp_path)
    score(inputs, a_run(tmp_path, spend=True))
    first = files_under(tmp_path / "score")
    assert sorted(first) == sorted(["ambience.mp3", "chime.mp3", LEDGER_FILE, "music-part1.mp3"])
    service.answer = b"bought again"
    score(inputs, a_run(tmp_path, spend=True), replace_score=True)
    again = files_under(tmp_path / "score")
    assert sorted(again) == sorted(first)
    assert {name for name, (data, _) in again.items() if data == b"bought again"} == set(first) - {LEDGER_FILE}


# ---- the gate and the stream ------------------------------------------------------------------


@pytest.mark.usefixtures("fake_ffmpeg", "joined", "service")
def test_a_ceiling_over_a_price_nobody_stated_refuses_the_run_before_it_buys(tmp_path: Path) -> None:
    """The rate is still the default, so a cap would be guarding a price DeckTalk invented."""
    inputs = an_inputs(tmp_path)
    with pytest.raises(ApprovalRequired):
        score(inputs, a_run(tmp_path, spend=True, max_cost=1.0))
    assert not (inputs.workspace.score_dir / "ambience.mp3").exists()


def test_a_cancelled_run_stops_before_it_reaches_the_first_item(tmp_path: Path) -> None:
    run = a_run(tmp_path)
    run.cancel.cancel()
    with pytest.raises(Cancelled):
        score(an_inputs(tmp_path), run)


def test_one_progress_line_is_reported_for_every_asset(tmp_path: Path) -> None:
    run = a_run(tmp_path)
    seen: list[StageProgress] = []
    run.machine.events.subscribe(lambda line: seen.append(line) if isinstance(line, StageProgress) else None)
    score(an_inputs(tmp_path), run)
    assert [line.label for line in seen] == ["ambience", "chime", "music", "score"]
    assert {line.unit for line in seen} == {Unit.SCORE_ITEM}
    assert {line.stage for line in seen} == {Stage.SCORE}
    assert seen[-1].done == seen[-1].total == 3


# ---- what a run selects -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("only", "names"),
    [
        pytest.param([1], {"ambience", "chime", "music"}, id="the effects and the bed cued in the section named"),
        # The ambience bed and the chime are cued in section one, and the music plays under any section.
        pytest.param([2], {"music"}, id="an effect cued in another section is left out"),
        pytest.param([7], set(), id="no section selected wants nothing"),
    ],
)
def test_only_keeps_what_the_sections_it_names_ask_for(tmp_path: Path, only: list[int], names: set[str]) -> None:
    result = score(an_inputs(tmp_path), a_run(tmp_path), only=only)
    assert {item.name for item in result.items} == names


UNBEDDED = TOML.replace("with_ambience = true\n", "")
"""The demo project with an ambience bed declared and no section that plays it."""


def test_a_bed_no_section_plays_is_neither_planned_nor_priced(tmp_path: Path, service: FakeService) -> None:
    """A run of the whole film plans what its sections play, so a bed nobody asked to hear is never bought."""
    inputs = an_inputs(tmp_path, UNBEDDED)
    assert {item.name for item in score(inputs, a_run(tmp_path)).items} == {"chime", "music"}
    without = an_inputs(tmp_path / "without", UNBEDDED.replace('[score.ambience]\nprompt = "a quiet room"\n', ""))
    assert stage.price(inputs).seconds == stage.price(without).seconds
    assert service.sounds == []


# ---- where the files go -----------------------------------------------------------------------


def test_every_default_path_is_the_workspace(tmp_path: Path) -> None:
    """What is bought lands in the score directory, and only the music joined from it lands under the build."""
    inputs = an_inputs(tmp_path, TOML.replace('music = "build/score/music.mp3"\n', ""))
    planned = stage.plan_items(inputs)
    assert {path.parent for item in planned for path in item.bought} == {inputs.workspace.score_dir}
    assert {item.out.parent for item in planned if item.parts} == {inputs.workspace.joined_dir}


def test_an_item_that_names_its_own_file_is_written_where_the_project_says(tmp_path: Path) -> None:
    toml = TOML.replace(
        '[score.effects.chime]\nprompt = "a bright chime"',
        '[score.effects.chime]\nprompt = "a bright chime"\nout = "media/chime.mp3"',
    )
    inputs = an_inputs(tmp_path, toml)
    chime = next(item for item in stage.plan_items(inputs) if item.name == "chime")
    assert chime.out == tmp_path / "media" / "chime.mp3"


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
@pytest.mark.parametrize(
    "written",
    [
        pytest.param("{not json", id="corrupt"),
        pytest.param('{"version": 1, "items": []}', id="older-shape"),
    ],
)
def test_a_ledger_that_does_not_read_is_refused_with_a_sentence_and_left_on_disk(
    tmp_path: Path, service: FakeService, written: str
) -> None:
    """The ledger is what this project paid for, so neither a rebuild nor a delete may decide to buy it again."""
    inputs = an_inputs(tmp_path)
    path = inputs.workspace.ledger_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(written, encoding="utf-8")
    with pytest.raises(InputError) as refused:
        score(inputs, a_run(tmp_path, spend=True))
    assert "ledger.json" in str(refused.value) and "Only buying every item it lists again" in str(refused.value)
    hint = refused.value.hint or ""
    assert not hint.startswith("Delete") and "costs money on a paid provider" in hint
    assert path.read_text(encoding="utf-8") == written
    assert not service.sounds and not service.music_requests


# ---- the service a run buys from ----------------------------------------------------------------


def test_the_sound_service_is_built_from_the_projects_base_timeout_and_the_machines_retries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made: list[tuple[FakeService, SoundContext]] = []

    def house(context: SoundContext) -> FakeService:
        made.append((FakeService(), context))
        return made[-1][0]

    sounds = stand_in_sounds(monkeypatch)
    sounds["elevenlabs"] = house
    run = a_run(tmp_path, spend=True)
    client = stage.client_for(run, an_inputs(tmp_path))
    ((built, context),) = made
    assert client is built
    assert context.base_url == "https://api.elevenlabs.io/v1"
    assert context.timeout_seconds == 600
    assert context.retries == run.machine.speech_providers.retries


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_a_paid_run_buys_through_the_adapter_the_stage_builds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeService()
    sounds = stand_in_sounds(monkeypatch)
    sounds["elevenlabs"] = lambda _context: fake
    run = a_run(tmp_path, spend=True)
    result = score(an_inputs(tmp_path), run)
    assert {item.outcome for item in result.items} == {SoundOutcome.GENERATED}
    assert [request.prompt for request in fake.sounds] == ["a quiet room", "a bright chime"]
    assert [request.prompt for request in fake.music_requests] == ["warm strings"]


# ---- what a paid run charges ------------------------------------------------------------------


@pytest.mark.usefixtures("fake_ffmpeg", "joined", "service")
def test_every_item_bought_is_charged_as_its_own_event_and_the_spend_is_marked_charged(tmp_path: Path) -> None:
    lines: list[Event] = []
    result = score(an_inputs(tmp_path, RATED), a_run(tmp_path, spend=True, lines=lines))
    charged = [line for line in lines if isinstance(line, SoundCharged)]
    assert [(line.name, line.kind, line.seconds) for line in charged] == [
        ("ambience", SoundKind.AMBIENCE, 25.0),
        ("chime", SoundKind.EFFECT, 0.5),
        ("music", SoundKind.MUSIC, 30.0),
    ]
    assert [line.dollars for line in charged] == pytest.approx([0.25, 0.01, 0.15])
    assert result.cost.state is CostState.CHARGED
    assert result.cost.dollars == 0.41


@pytest.mark.usefixtures("fake_ffmpeg", "joined", "service")
def test_a_run_that_keeps_every_item_charges_nothing(tmp_path: Path) -> None:
    inputs = an_inputs(tmp_path, RATED)
    score(inputs, a_run(tmp_path, spend=True))
    lines: list[Event] = []
    again = score(inputs, a_run(tmp_path, spend=True, lines=lines))
    assert [line for line in lines if isinstance(line, SoundCharged)] == []
    assert again.cost.state is CostState.ESTIMATE
    assert again.cost.dollars == 0


@pytest.mark.usefixtures("fake_ffmpeg")
def test_each_music_part_is_charged_as_it_is_bought(
    tmp_path: Path, service: FakeService, joined: list[tuple[list[Path], Path]]
) -> None:
    """A part is paid for the moment the service answers, so a run stopped half way has charged each part it bought."""
    lines: list[Event] = []
    toml = RATED.replace("duration_seconds = 30", "duration_seconds = 600")
    score(an_inputs(tmp_path, toml), a_run(tmp_path, spend=True, lines=lines))
    parts = [line for line in lines if isinstance(line, SoundCharged) and line.kind is SoundKind.MUSIC]
    assert len(parts) == len(service.music_requests) == len(joined[0][0]) == 2
    assert sum(line.seconds for line in parts) == 600


@pytest.mark.usefixtures("fake_ffmpeg", "joined", "service")
def test_a_paid_runs_charged_cost_adds_up_its_charge_lines_and_stays_under_its_ceiling(tmp_path: Path) -> None:
    """The charged cost is the `sound.charged` lines added up, and never more than the run was approved at."""
    lines: list[Event] = []
    toml = RATED.replace("duration_seconds = 30", "duration_seconds = 600")
    result = score(an_inputs(tmp_path, toml), a_run(tmp_path, spend=True, lines=lines))
    charged = [line for line in lines if isinstance(line, SoundCharged)]
    [priced] = [line for line in lines if isinstance(line, CostPriced)]
    assert result.cost.dollars == up_to_the_cent(line.dollars for line in charged)
    assert result.cost.seconds == sum(line.seconds for line in charged)
    assert result.cost.dollars <= priced.cost.ceiling_dollars


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_a_sound_whose_reply_broke_is_on_the_stream_and_in_the_ceiling_never_the_dollars(
    tmp_path: Path, service: FakeService, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The chime's reply broke after it was sent, so it may be billed: a flagged line, and the ceiling alone."""
    answered = service.effect

    def breaks_on_the_chime(request: SoundRequest, *, output_format: str) -> bytes:
        if service.sounds:
            raise ProviderError("the reply broke. The request was possibly charged.", possibly_charged=True)
        return answered(request, output_format=output_format)

    monkeypatch.setattr(service, "effect", breaks_on_the_chime)
    lines: list[Event] = []
    with pytest.raises(ProviderError) as refused:
        score(an_inputs(tmp_path, RATED), a_run(tmp_path, spend=True, lines=lines))
    charged = [line for line in lines if isinstance(line, SoundCharged)]
    assert [(line.name, line.possibly_charged) for line in charged] == [("ambience", False), ("chime", True)]
    result = refused.value.result
    assert isinstance(result, ScoreResult)
    assert result.error is not None and result.error.code is ErrorCode.PROVIDER
    assert result.cost.state is CostState.CHARGED
    assert result.cost.dollars == up_to_the_cent([charged[0].dollars])
    assert result.cost.ceiling_dollars == up_to_the_cent(line.dollars for line in charged)


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_a_score_interrupted_after_it_bought_is_cancelled_with_what_it_bought(
    tmp_path: Path, service: FakeService, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The music request was out when the Ctrl-C landed, so it may be billed: a flagged line, in the ceiling alone."""

    def interrupted(_body: Mapping[str, Any], *, output_format: str) -> bytes:  # noqa: ARG001
        raise KeyboardInterrupt

    monkeypatch.setattr(service, "music", interrupted)
    lines: list[Event] = []
    with pytest.raises(Cancelled) as stopped:
        score(an_inputs(tmp_path, RATED), a_run(tmp_path, spend=True, lines=lines))
    assert isinstance(stopped.value.__cause__, KeyboardInterrupt)
    result = stopped.value.result
    assert isinstance(result, ScoreResult)
    charged = [line for line in lines if isinstance(line, SoundCharged)]
    assert [(line.name, line.possibly_charged) for line in charged] == [
        ("ambience", False),
        ("chime", False),
        ("music", True),
    ]
    assert result.cost.dollars == up_to_the_cent(line.dollars for line in charged if not line.possibly_charged)
    assert result.cost.ceiling_dollars == up_to_the_cent(line.dollars for line in charged)
    assert result.cost.ceiling_dollars > result.cost.dollars


@pytest.mark.usefixtures("fake_ffmpeg", "joined", "service")
def test_a_score_interrupted_after_its_loop_is_cancelled_with_what_it_bought(tmp_path: Path) -> None:
    """A Ctrl-C after the last item was bought, as the stage closes, still carries every charge."""
    lines: list[Event] = []
    run = a_run(tmp_path, spend=True, lines=lines)
    progress = run.progress

    def closing(stage_: Stage, *, done: int, total: int, **rest: Any) -> None:
        if done == total:
            raise KeyboardInterrupt
        progress(stage_, done=done, total=total, **rest)

    run.progress = closing  # ty: ignore[invalid-assignment]
    with pytest.raises(Cancelled) as stopped:
        score(an_inputs(tmp_path, RATED), run)
    assert isinstance(stopped.value.__cause__, KeyboardInterrupt)
    result = stopped.value.result
    assert isinstance(result, ScoreResult)
    charged = [line.dollars for line in lines if isinstance(line, SoundCharged)]
    assert charged
    assert result.cost.dollars == up_to_the_cent(charged)


@pytest.mark.usefixtures("fake_ffmpeg", "joined", "service")
def test_a_sound_the_disk_refuses_after_it_was_paid_for_reports_what_the_run_bought(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = Path.write_bytes

    def full(self: Path, data: bytes) -> int:
        if "score" in self.parts:
            raise OSError(28, "No space left on device", str(self))
        return real(self, data)

    monkeypatch.setattr(Path, "write_bytes", full)
    lines: list[Event] = []
    with pytest.raises(InputError, match="No space left on device") as refused:
        score(an_inputs(tmp_path, RATED), a_run(tmp_path, spend=True, lines=lines))
    charged = [line.dollars for line in lines if isinstance(line, SoundCharged)]
    assert charged
    result = refused.value.result
    assert isinstance(result, ScoreResult)
    assert result.cost.dollars == up_to_the_cent(charged)


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_a_score_refused_before_any_request_was_paid_carries_no_result(
    tmp_path: Path, service: FakeService, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing was bought, so the refusal reads as any other rather than as a score that bought nothing."""

    def refused(_body: Mapping[str, Any], *, output_format: str) -> bytes:  # noqa: ARG001
        raise ProviderError("could not reach the sound provider.", reached=False)

    monkeypatch.setattr(service, "effect", refused)
    with pytest.raises(ProviderError) as raised:
        score(an_inputs(tmp_path, RATED), a_run(tmp_path, spend=True))
    assert raised.value.result is None


@pytest.mark.usefixtures("fake_ffmpeg", "joined", "service")
def test_a_score_that_may_not_spend_interrupted_carries_no_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run that may not spend buys nothing, so a Ctrl-C in it carries no price in place of a cost."""

    def interrupted(*_args: object, **_kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(stage, "_kept", interrupted)
    monkeypatch.setattr(stage, "_row", interrupted)
    with pytest.raises(Cancelled) as stopped:
        score(an_inputs(tmp_path, RATED), a_run(tmp_path, spend=False))
    assert stopped.value.result is None


# ---- what a stopped run leaves in the ledger ----------------------------------------------------


@pytest.mark.usefixtures("fake_ffmpeg", "service")
def test_a_sound_that_cannot_be_measured_is_still_recorded_as_bought(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The sound is paid for whatever the measurement says, so the next run must not buy it again."""

    def unreadable(_path: Path) -> float:
        raise ToolError("ffprobe could not read the file.")

    monkeypatch.setattr(ffmpeg, "probe_duration", unreadable)
    inputs = an_inputs(tmp_path, EFFECT)
    with pytest.raises(ToolError):
        score(inputs, a_run(tmp_path, spend=True))
    ledger = Ledger.read(inputs.workspace.ledger_path)
    assert ledger is not None
    row = ledger.of("whoosh")
    assert row is not None and row.seconds is None
    assert not stage.price(inputs).buys


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_a_sound_bought_at_a_rate_nobody_stated_is_carried_by_the_refusal_that_follows(
    tmp_path: Path, service: FakeService, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The rate is zero until somebody states it, and the requests were sent all the same."""

    def refused(_request: SoundRequest, *, output_format: str) -> bytes:  # noqa: ARG001
        raise ProviderError("the service refused the music", reached=True)

    monkeypatch.setattr(service, "music", refused)
    with pytest.raises(ProviderError) as raised:
        score(an_inputs(tmp_path), a_run(tmp_path, spend=True))
    result = raised.value.result
    assert isinstance(result, ScoreResult)
    assert result.cost.seconds == 25.5
    assert "no rate" in result.cost.sentence


@dataclass
class RefusesTheChime(FakeService):
    """A sound service that answers the ambience bed and refuses the effect after it."""

    def effect(self, request: SoundRequest, *, output_format: str) -> bytes:
        if request.kind is SoundKind.EFFECT:
            raise ProviderError("the service refused the chime", reached=True)
        return super().effect(request, output_format=output_format)


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_a_replace_stopped_half_way_is_finished_by_a_run_without_the_flag(
    tmp_path: Path, service: FakeService, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bed was replaced before the stop, so the next run buys the chime and the music and never the bed again."""
    inputs = an_inputs(tmp_path, RATED)
    score(inputs, a_run(tmp_path, spend=True))
    monkeypatch.setattr(stage, "client_for", lambda _run, _inputs: RefusesTheChime())
    with pytest.raises(ProviderError) as stopped:
        score(inputs, a_run(tmp_path, spend=True), replace_score=True)
    assert (stopped.value.hint or "").endswith(stage.RESUME_A_REPLACE)
    rest = FakeService()
    monkeypatch.setattr(stage, "client_for", lambda _run, _inputs: rest)
    score(inputs, a_run(tmp_path, spend=True))
    assert [request.prompt for request in rest.sounds] == ["a bright chime"]
    assert [request.prompt for request in rest.music_requests] == ["warm strings"]
    assert len(service.sounds) == 2


@pytest.mark.usefixtures("fake_ffmpeg", "joined", "service")
def test_a_replace_stopped_inside_the_music_keeps_the_part_it_had_just_bought(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first part was paid for by the stopped run, so the run that finishes it buys the second part alone."""
    inputs = an_inputs(tmp_path, LONG_MUSIC)
    score(inputs, a_run(tmp_path, spend=True))
    monkeypatch.setattr(stage, "client_for", lambda _run, _inputs: RefusesTheSecondPart())
    with pytest.raises(ProviderError):
        score(inputs, a_run(tmp_path, spend=True), replace_score=True)
    rest = FakeService()
    monkeypatch.setattr(stage, "client_for", lambda _run, _inputs: rest)
    score(inputs, a_run(tmp_path, spend=True))
    assert rest.sounds == []
    assert [request.part for request in rest.music_requests] == [2]


@pytest.mark.usefixtures("fake_ffmpeg")
def test_a_replaced_sound_that_cannot_be_measured_is_not_bought_again_by_the_run_that_finishes(
    tmp_path: Path, service: FakeService, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The replacing run paid for the sound and recorded it, so marking it unfinished would buy it a third time."""

    def unreadable(_path: Path) -> float:
        raise ToolError("ffprobe could not read the file.")

    inputs = an_inputs(tmp_path, EFFECT)
    score(inputs, a_run(tmp_path, spend=True))
    monkeypatch.setattr(ffmpeg, "probe_duration", unreadable)
    with pytest.raises(ToolError) as stopped:
        score(inputs, a_run(tmp_path, spend=True), replace_score=True)
    assert (stopped.value.hint or "").endswith(stage.RESUME_A_REPLACE)
    assert len(service.sounds) == 2
    assert not stage.price(inputs).buys


@dataclass
class Unreachable(FakeService):
    """A sound service no request ever reaches, as when the machine is offline."""

    def effect(self, request: SoundRequest, *, output_format: str) -> bytes:  # noqa: ARG002
        raise ProviderError("the service could not be reached", reached=False)


@pytest.mark.usefixtures("fake_ffmpeg", "joined", "service")
def test_a_replace_that_never_reached_the_service_leaves_every_bought_sound_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing was replaced, so the next run that may spend must find nothing to buy."""
    inputs = an_inputs(tmp_path, RATED)
    score(inputs, a_run(tmp_path, spend=True))
    before = Ledger.read(inputs.workspace.ledger_path)
    monkeypatch.setattr(stage, "client_for", lambda _run, _inputs: Unreachable())
    with pytest.raises(ProviderError) as stopped:
        score(inputs, a_run(tmp_path, spend=True), replace_score=True)
    assert "--replace-score" not in (stopped.value.hint or "")
    assert Ledger.read(inputs.workspace.ledger_path) == before
    assert not stage.price(inputs).buys


@pytest.mark.usefixtures("fake_ffmpeg", "joined", "service")
def test_a_run_refused_its_approval_to_replace_says_nothing_about_the_flag(tmp_path: Path) -> None:
    inputs = an_inputs(tmp_path, RATED)
    score(inputs, a_run(tmp_path, spend=True))
    before = Ledger.read(inputs.workspace.ledger_path)
    with pytest.raises(ApprovalRequired) as refused:
        score(inputs, a_run(tmp_path, spend=True, max_cost=0.0), replace_score=True)
    assert "--replace-score" not in (refused.value.hint or "")
    assert Ledger.read(inputs.workspace.ledger_path) == before


@pytest.mark.parametrize("name", ["music", "ambience"])
def test_an_effect_named_as_the_music_or_the_bed_is_refused(tmp_path: Path, name: str) -> None:
    """The ledger keeps one row per name, so the two would write over each other's row on every run."""
    toml = TOML.replace("[score.effects.chime]", f"[score.effects.{name}]")
    with pytest.raises(InputError, match=rf"\[score.effects.{name}\] has the name the ledger keeps the {name} under"):
        stage.plan_items(an_inputs(tmp_path, toml))


@pytest.mark.parametrize("out", ["score/ambience.mp3", "score/music-part1.mp3", "build/score/music.mp3"])
def test_two_items_written_to_one_file_are_refused(tmp_path: Path, out: str) -> None:
    toml = TOML.replace('prompt = "a bright chime"', f'prompt = "a bright chime"\nout = "{out}"')
    with pytest.raises(InputError, match=f"are both written to {out}"):
        stage.plan_items(an_inputs(tmp_path, toml))


def test_music_written_onto_one_of_its_own_parts_is_refused(tmp_path: Path) -> None:
    """The join would write the whole piece over a part that was bought, which no later join could read again."""
    toml = TOML.replace('prompt = "warm strings"', 'prompt = "warm strings"\nout = "score/music-part1.mp3"')
    with pytest.raises(InputError, match=r"the music is written to score/music-part1.mp3, .* one of its parts"):
        stage.plan_items(an_inputs(tmp_path, toml))


# ---- where each request's settings come from -------------------------------------------------

TUNED = TOML.replace(
    '[score.effects.chime]\nprompt = "a bright chime"\n',
    '[score.effects]\nduration_seconds = 1.5\n\n[score.effects.chime]\nprompt = "a bright chime"\n\n'
    '[score.effects.tap]\nprompt = "a tap"\nduration_seconds = 0.2\nmodel = "taps_v1"\n',
).replace(
    '[score.ambience]\nprompt = "a quiet room"\n',
    '[score.ambience]\nprompt = "a quiet room"\nmodel = "rooms_v1"\n',
)
"""The test project with the effects' own default, one effect that sets its own, and the bed's model."""


def bodies(inputs: Inputs) -> dict[str, Mapping[str, Any]]:
    """The first request body of every planned item, by name."""
    return {item.name: item.bodies[0] for item in stage.plan_items(inputs)}


def test_each_item_is_asked_for_with_the_settings_of_its_own_table(tmp_path: Path) -> None:
    sent = bodies(an_inputs(tmp_path, TUNED))
    assert (sent["ambience"]["model_id"], sent["ambience"]["duration_seconds"]) == ("rooms_v1", 25.0)
    assert (sent["chime"]["model_id"], sent["chime"]["duration_seconds"]) == ("eleven_text_to_sound_v2", 1.5)
    assert (sent["tap"]["model_id"], sent["tap"]["duration_seconds"]) == ("taps_v1", 0.2)
    assert sent["music"]["music_length_ms"] == 30_000


def test_an_override_reaches_the_bed_whose_table_also_holds_its_prompt(tmp_path: Path) -> None:
    """The bed's settings are read once, by the settings layer, so the environment and --set reach them."""
    write_project(tmp_path, TUNED)
    environ = {"DECKTALK_SCORE_AMBIENCE_MODEL": "rooms_v2", "DECKTALK_SCORE_MUSIC_DURATION_SECONDS": "60"}
    sent = bodies(Inputs.load(tmp_path, environ=environ))
    assert sent["ambience"]["model_id"] == "rooms_v2"
    assert sent["music"]["music_length_ms"] == 60_000


def test_the_ledger_digests_of_the_regrouped_defaults_are_the_ones_bought_before(tmp_path: Path) -> None:
    """A score bought under the old tables is not bought again: the defaults ask for the same request."""
    assert {item.name: item.digest for item in stage.plan_items(an_inputs(tmp_path))} == LEDGER_DIGESTS


def test_moving_the_base_url_moves_no_digest(tmp_path: Path) -> None:
    """Another host of the same service, or a local mock, is sent the same request, so nothing is bought again."""
    write_project(tmp_path, TOML)
    machine = {"elevenlabs": {"base_url": "https://api.eu.residency.elevenlabs.io/v1"}}
    moved = Inputs.load(tmp_path, environ={}, machine=machine)
    assert moved.settings.elevenlabs.base_url == machine["elevenlabs"]["base_url"]
    assert {item.name: item.digest for item in stage.plan_items(moved)} == LEDGER_DIGESTS


LEDGER_DIGESTS = {
    "ambience": "ad67a63b2d29b43b",
    "chime": "80835435cc361352",
    "music": "0d580aae66c361e5",
}
"""The digest of every item of the test project at the defaults, computed by the code before the regroup.

The digest no longer reads `base_url` and is taken over the endpoint as the sound provider publishes
it, which at the default base is the same text the digest was always taken over, so these did not move.
"""


@pytest.mark.parametrize("name", ["model", "duration_seconds", "prompt_influence"])
def test_an_effect_named_after_a_shared_setting_is_refused_by_name(tmp_path: Path, name: str) -> None:
    toml = TOML.replace("[score.effects.chime]", f"[score.effects.{name}]")
    with pytest.raises(InputError, match=rf"\[score.effects.{name}\] is named after a setting"):
        an_inputs(tmp_path, toml)


def test_a_misspelt_setting_among_the_effects_is_a_note_and_not_a_refusal(tmp_path: Path) -> None:
    toml = TOML.replace("[score.effects.chime]", "[score.effects]\nduraton_seconds = 1.0\n\n[score.effects.chime]")
    inputs = an_inputs(tmp_path, toml)
    (said,) = inputs.notes
    assert said.endswith("[score.effects]: ignoring unknown key 'duraton_seconds' (did you mean 'duration_seconds'?).")
    assert set(inputs.document.score.effects) == {"chime"}


# ---- the request a provider is handed, and the digest it is bought under ------------------------


@pytest.mark.usefixtures("fake_ffmpeg", "joined")
def test_a_sound_provider_is_handed_decktalk_s_request_and_never_a_vendor_s_body(
    tmp_path: Path, service: FakeService
) -> None:
    """A host's own provider reads the request in DeckTalk's words, and renders its own body from it."""
    score(an_inputs(tmp_path), a_run(tmp_path, spend=True))
    bed, chime = service.sounds
    assert bed == SoundRequest(SoundKind.AMBIENCE, "a quiet room", 25.0, "eleven_text_to_sound_v2", True, 0.3)
    assert (chime.kind, chime.prompt, chime.loop) == (SoundKind.EFFECT, "a bright chime", False)
    (music,) = service.music_requests
    assert (music.kind, music.prompt, music.seconds, music.part, music.parts) == (
        SoundKind.MUSIC,
        "warm strings",
        30,
        1,
        1,
    )


LESSON = (
    "calm, minimal instrumental for a lesson: soft piano and warm pads, slow, no drums, unobtrusive under a narrator"
)
"""The documented music prompt, which the digests below were taken over."""

DOCUMENTED = f"""
[project]
name = "demo"

[[section]]
number = 1
page = "deck/index.html"
scene = "1"
with_ambience = true

[mix]
music = "media/bed.mp3"
ambience = "media/room.mp3"

[[mix.effect]]
file = "score/tick.mp3"
section = 1
cue = "1.1:open"

[score.music]
prompt = "{LESSON}"
duration_seconds = 120

[score.ambience]
prompt = "quiet lecture hall room tone, distant HVAC, no voices, steady"

[score.effects.tick]
prompt = "soft interface click, single, short, no reverb"

[score.effects.whoosh]
prompt = "a fast whoosh"
duration_seconds = 1.5
prompt_influence = 0.7
model = "eleven_text_to_sound_v2"
"""
"""The score of `docs/concepts/sound.mdx`, with one effect that sets every setting of its own."""

BOUGHT_DIGESTS = {
    "ambience": ("a52e4ea27dd84098", ("a52e4ea27dd84098",)),
    "tick": ("54fa2ad4b082646d", ("54fa2ad4b082646d",)),
    "whoosh": ("984032abcd93de7a", ("984032abcd93de7a",)),
    "music": ("ecc6f10d8a373b42", ("60071448f88312b5",)),
}
"""Truth: each item's ledger digest and its parts' digests as the score computed them before requests were typed."""

PARTED_DIGESTS = ("8c393006b73b2153", ("f16b9d814d1a7d86", "a8b6245fc83900c6", "37844480d58c066e"))
"""Truth: the same music asked for in three parts of a third of 70 seconds, as the score computed it before."""


def digests(inputs: Inputs) -> dict[str, tuple[str, tuple[str, ...]]]:
    """Every planned item's ledger digest and the digest of each request it sends, by name."""
    return {
        item.name: (item.digest, tuple(ledger_module.request_digest(item.endpoint, body) for body in item.bodies))
        for item in stage.plan_items(inputs)
    }


def test_a_sound_bought_before_requests_were_typed_is_never_bought_again(tmp_path: Path) -> None:
    """The digest is taken over the adapter's body, which renders every request as the score once wrote it."""
    assert digests(an_inputs(tmp_path / "whole", DOCUMENTED)) == BOUGHT_DIGESTS
    parted = DOCUMENTED.replace("duration_seconds = 120\n", "duration_seconds = 70\nchunk_max_seconds = 30\n")
    assert digests(an_inputs(tmp_path / "parted", parted))["music"] == PARTED_DIGESTS
