"""Stage 4: the music, the ambience bed and the effects this project describes are generated.

    score/<name>.mp3          one bought file per ambience bed and effect, named by its item
    score/music-part<n>.mp3   each part of the music, bought in turn
    score/ledger.json         what this project has already bought, one row per item with its request's digest
    build/score/music.mp3     the music joined from its parts, which is a cache

It runs after `record`, so the unpaid draft loop still stops at a recording and every sound a run
buys is already bought by the time the film is cut. `narrate` is the other stage that buys, with
`cue` and `record` between the two, so a run that reaches here has nothing left to pay for.

Ambience and effects are one sound request each, and music is asked for in chunks of at most
`[score.music] chunk_max_seconds` and joined with a crossfade, because the service will not
write a long piece in one answer. Every request is priced by the seconds of audio it asks for, at
the per-minute rate its kind's own table states.

A sound is bought from one service, which `speech.sound` builds and describes, so the stage asks
that module directly and names no vendor. `client_for` is where it is built, and where a test
stands a fake in.

Every path this stage writes comes from `Workspace`, so no directory is spelled here. What is
bought lands in the score directory, `[score] dir`, which the project commits, so deleting the build
directory never buys a sound again. Each file is named by its item, so buying one again writes over
the one file the project keeps. The music joined from its parts is free to make again, so it is a
cache under the build, joined again by any run that finds its parts and not the piece.

What has already been bought is `ledger.py`, one typed file beside the audio rather than a cache
beside every output, and an item whose request still matches its row is kept rather than bought
again. Everything bought here is paid for, so this stage takes no `force`, which never spends. An
item is bought again only once its request moves or its bought audio is gone, or when
`replace_score` says to buy every item again, which a run that may not spend ignores because it has
nothing to replace a bought sound with. A replacing run that stops after it has paid for something
marks every row it did not finish as unfinished, so it is finished by a run without the flag, which
buys only what the stopped one did not reach.

Nothing is bought without `run.approve`, so a run that may not spend reports the plan and buys
nothing. All it may write is the music joined again from kept parts, with its ledger row when the
join itself moved, which costs nothing.
The run's own `spend` is the only thing that says so, because a second flag beside it could be set
to contradict the gate. The sound provider is built only once something is bought, every paid
request is a `sound.charged` line the moment the provider answers, and the cost a run that bought
something reports is marked charged.

`only` names section numbers, because that is what every other stage takes, and the score's own
items are named rather than numbered. An effect is wanted when a `[[mix.effect]]` row cues it in a
selected section or the run names no section, the ambience bed is wanted only when a selected recorded
section asks for one, and the music is wanted whenever any section is selected, because one piece of
music plays under the whole film.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import Any

from decktalk.errors import HALTS, DeckTalkError, ErrorInfo, InputError, ProviderError, as_refusal
from decktalk.events import Level, SoundCharged, Unit
from decktalk.files import replace_all
from decktalk.findings import Code, Location, judge
from decktalk.inputs import Inputs, MusicSpec, SoundSpec
from decktalk.machine.run import Run
from decktalk.media import audio, ffmpeg
from decktalk.pipeline import Stage
from decktalk.results import Cost, CostState, ScoreResult, SoundItem, SoundKind, SoundOutcome
from decktalk.settings import AmbienceConfig, EffectConfig, MusicConfig
from decktalk.speech import sound
from decktalk.speech.sound import SoundProvider, SoundRequest
from decktalk.stages import selects
from decktalk.stages.cost import Buy, charge_of, cost_of
from decktalk.stages.score.ledger import (
    UNFINISHED_DIGEST,
    Ledger,
    SoundEntry,
    request_digest,
)

AMBIENCE_NAME = "ambience"
"""What the ambience bed is called, which is the one item the `[score]` table does not name."""

MUSIC_NAME = "music"
"""What the music is called, which the `[score]` table does not name either."""


@dataclass(frozen=True)
class Planned:
    """One item this run would generate, worked out before anything is bought.

    A sound carries one request and music carries one per chunk, so the same row describes both and
    the ledger is keyed on the whole of it rather than on whichever half a reader looked at. Each
    request's body is the one the service reads, which is what a digest is taken over.
    """

    name: str
    kind: SoundKind
    prompt: str
    out: Path
    endpoint: str
    requests: tuple[SoundRequest, ...]
    bodies: tuple[Mapping[str, Any], ...]
    digest: str
    parts: tuple[Path, ...] = ()
    """Where each bought part of the music is kept, in the order they are joined into `out`."""

    @property
    def bought(self) -> tuple[Path, ...]:
        """The files buying this item wrote, which are its parts for the music and its one file for a sound."""
        return self.parts or (self.out,)

    @property
    def seconds(self) -> float:
        """How many seconds of audio this item asks for, which is what its price is worked out on."""
        return sum(request.seconds for request in self.requests)

    @property
    def request(self) -> str:
        """What was asked for, as JSON on one line with its keys sorted, which the ledger keeps for a reader."""
        return json.dumps(self.bodies[0] if len(self.bodies) == 1 else list(self.bodies), sort_keys=True)


def sound_request(spec: SoundSpec, cfg: AmbienceConfig | EffectConfig, kind: SoundKind) -> SoundRequest:
    """What one ambience bed or one effect asks for, with its table's settings filling what the item left out.

    An ambience bed plays under whole sections, so it is asked for as audio that meets its own end.
    """
    return SoundRequest(
        kind=kind,
        prompt=spec.prompt,
        seconds=spec.duration_seconds if spec.duration_seconds is not None else cfg.duration_seconds,
        model=spec.model or cfg.model,
        loop=kind is SoundKind.AMBIENCE,
        influence=spec.prompt_influence if spec.prompt_influence is not None else cfg.prompt_influence,
    )


def music_requests(spec: MusicSpec, cfg: MusicConfig) -> tuple[SoundRequest, ...]:
    """One request per chunk of the music, each carrying the same prompt and its place in the piece.

    The service writes at most `chunk_max_seconds` in one answer, so longer music is asked for in
    equal parts and each part is told which one it is, which is what keeps the key and the tempo.
    """
    parts = max(1, math.ceil(cfg.duration_seconds / cfg.chunk_max_seconds))
    each = cfg.duration_seconds / parts
    return tuple(
        SoundRequest(
            kind=SoundKind.MUSIC,
            prompt=spec.prompt,
            seconds=each,
            model=cfg.model,
            instrumental=spec.force_instrumental,
            part=index + 1,
            parts=parts,
        )
        for index in range(parts)
    )


def _out(inputs: Inputs, named: str | None, default: Path) -> Path:
    """Where one item is written, which is the path the project names or the workspace's own."""
    return inputs.path(named) if named else default


def plan_items(inputs: Inputs) -> list[Planned]:
    """Every item the `[score]` table declares, in the order the table declares them.

    Nothing here reads the disk or the network, so what a run would ask for can be read without
    asking for it, which is what prices a run before it spends. Each request is named in its digest
    by the endpoint the service publishes, which leaves out `base_url`, so a project that moves to
    another host of the same service keeps every sound it bought.
    """
    spec = inputs.document.score
    mix = inputs.document.mix
    cfg = inputs.settings.score
    effects, music = sound.endpoint(SoundKind.EFFECT), sound.endpoint(SoundKind.MUSIC)
    kept = inputs.workspace.score_dir
    items: list[Planned] = []
    if spec.ambience is not None:
        bed = sound_request(spec.ambience, cfg.ambience, SoundKind.AMBIENCE)
        body = sound.request_body(bed)
        items.append(
            Planned(
                name=AMBIENCE_NAME,
                kind=SoundKind.AMBIENCE,
                prompt=spec.ambience.prompt,
                out=_out(inputs, spec.ambience.out or mix.ambience, kept / f"{AMBIENCE_NAME}.mp3"),
                endpoint=effects,
                requests=(bed,),
                bodies=(body,),
                digest=request_digest(effects, body),
            )
        )
    for name, effect in spec.effects.items():
        asked = sound_request(effect, cfg.effects, SoundKind.EFFECT)
        body = sound.request_body(asked)
        items.append(
            Planned(
                name=name,
                kind=SoundKind.EFFECT,
                prompt=effect.prompt,
                out=_out(inputs, effect.out, kept / f"{name}.mp3"),
                endpoint=effects,
                requests=(asked,),
                bodies=(body,),
                digest=request_digest(effects, body),
            )
        )
    if spec.music is not None:
        chunks = music_requests(spec.music, cfg.music)
        bodies = tuple(sound.request_body(chunk) for chunk in chunks)
        whole = {"chunks": list(bodies), "crossfade_seconds": cfg.music.crossfade_seconds}
        items.append(
            Planned(
                name=MUSIC_NAME,
                kind=SoundKind.MUSIC,
                prompt=spec.music.prompt,
                out=_out(inputs, spec.music.out or mix.music, inputs.workspace.joined_music),
                endpoint=music,
                requests=chunks,
                bodies=bodies,
                digest=request_digest(music, whole),
                parts=tuple(kept / f"{MUSIC_NAME}-part{index + 1}.mp3" for index in range(len(chunks))),
            )
        )
    _apart(inputs, items)
    return items


def _apart(inputs: Inputs, items: Sequence[Planned]) -> None:
    """Refuse two items that share a ledger row or a file, because each run would then buy one of them again.

    The ledger keeps one row per name, and the bed and the music are named by their kind, so an effect
    named as one of them would write over its row on every run. Two items written to one file would
    each find the other's audio there, and music joined onto one of its own parts would write over a
    part that was bought.
    """
    named: dict[str, Planned] = {}
    written: dict[Path, Planned] = {}
    for item in items:
        other = named.setdefault(item.name, item)
        if other is not item:
            # An effect's name is its table's key, so two items of one name are an effect and the bed or the music.
            kept = item if other.kind is SoundKind.EFFECT else other
            raise InputError(
                f"[score.effects.{item.name}] has the name the ledger keeps {_named(kept)} under, so each run "
                "would buy one of the two again.",
                hint="Give the effect another name.",
            )
        if item.out in item.parts:
            raise InputError(
                f"{_named(item)} is written to {inputs.relative(item.out).as_posix()}, which is where this stage "
                "keeps one of its parts, so the join would write over a part that was bought.",
                hint="Give it another `out`.",
            )
        for path in (item.out, *item.parts):
            other = written.setdefault(path, item)
            if other is not item:
                raise InputError(
                    f"{_named(other)} and {_named(item)} are both written to {inputs.relative(path).as_posix()}, "
                    "so each would write over the other.",
                    hint="Give one of them another `out`.",
                )


def wanted(inputs: Inputs, only: Sequence[int] | None) -> Callable[[Planned], bool]:
    """Whether one item belongs to this run, which is whether a section it selects plays it.

    A section is what every other stage selects on, so this is where the film's own sections are
    read back into the names the score table uses. The ambience bed plays only under a recorded
    section that asks for it, so a bed no selected section asks for is never bought, whether the run
    names its sections or not. A run that names no section keeps every effect the table declares.
    """
    chosen = selects(only)
    document = inputs.document
    played = any(chosen(section.number) for section in document.sections)
    bedded = any(chosen(section.number) for section in document.recorded_sections if section.with_ambience)
    cued = {inputs.path(row.file) for row in document.mix.effects if chosen(row.section)}

    def keeps(item: Planned) -> bool:
        if item.kind is SoundKind.MUSIC:
            return played
        if item.kind is SoundKind.AMBIENCE:
            return bedded
        return only is None or item.out in cued

    return keeps


def stale(ledger: Ledger, item: Planned) -> bool:
    """Whether this item has to be bought, which is when its request moved or its bought audio is not there."""
    entry = ledger.of(item.name)
    return entry is None or entry.digest != item.digest or not all(path.is_file() for path in item.bought)


def unjoined(item: Planned) -> bool:
    """Whether this item's parts are all kept and the piece joined from them is not, which costs nothing to make."""
    return bool(item.parts) and not item.out.is_file() and all(part.is_file() for part in item.parts)


def ready(inputs: Inputs) -> bool:
    """Whether the score has bought something and every piece joined from bought parts is in place to mix."""
    held = inputs.workspace.score_dir
    return held.is_dir() and any(held.iterdir()) and not any(unjoined(item) for item in plan_items(inputs))


def _held(ledger: Ledger, item: Planned, *, replace: bool) -> frozenset[int]:
    """The music parts a run keeps rather than buys: bought before, under the same request, and still on disk.

    A run told to replace the score keeps no part, and a sound has no parts to keep.
    """
    previous = None if replace else ledger.of(item.name)
    known = previous.parts if previous is not None else ()
    return frozenset(
        index
        for index, (body, part) in enumerate(zip(item.bodies, item.parts, strict=False))
        if index < len(known) and known[index] == request_digest(item.endpoint, body) and part.is_file()
    )


def _buys(items: Sequence[Planned], held: Mapping[str, frozenset[int]], *, covered: tuple[int, ...]) -> list[Buy]:
    """What these items buy, one request at a time: every body but the music parts `held` names.

    Every request is a sound of its item's kind, priced on the seconds of audio it asks for, and each
    covers the sections the run selects, because the score plays under all of them.
    """
    return [
        Buy(seconds=request.seconds, sections=covered, kind=item.kind)
        for item in items
        for index, request in enumerate(item.requests)
        if index not in held.get(item.name, frozenset())
    ]


def _covered(inputs: Inputs, only: Sequence[int] | None) -> tuple[int, ...]:
    """The sections a run of the score selects, which every sound it buys plays under."""
    chosen = selects(only)
    return tuple(section.number for section in inputs.document.sections if chosen(section.number))


def _to_buy(ledger: Ledger, item: Planned, *, replace: bool) -> float:
    """How many seconds of audio this item still asks for, which is every request but the parts held."""
    held = {item.name: _held(ledger, item, replace=replace)}
    return sum(buy.seconds for buy in _buys([item], held, covered=()))


def price(inputs: Inputs, *, only: Sequence[int] | None = None, replace_score: bool = False) -> Cost:
    """What a run of this stage with these options would buy, read from the plan and the ledger alone.

    It opens no run and builds no client, so a caller prices a score without touching the
    project's lock, its events or the service. A run told to replace the score buys every item it
    selects, so that is what it is priced at.
    """
    keeps = wanted(inputs, only)
    planned = [item for item in plan_items(inputs) if keeps(item)]
    ledger = Ledger.read(inputs.workspace.ledger_path) or Ledger()
    fresh = [item for item in planned if replace_score or stale(ledger, item)]
    held = {item.name: _held(ledger, item, replace=replace_score) for item in fresh}
    return cost_of(inputs, _buys(fresh, held, covered=_covered(inputs, only)))


def client_for(run: Run, inputs: Inputs) -> SoundProvider:
    """The sound service, built for this project's settings and its own `.env`.

    How often a busy request is sent again is the machine's decision, the one its voices are held to.
    """
    retries = run.machine.speech_providers.retries
    return sound.provider(sound.context(inputs.settings, inputs.env, retries=retries))


def _keep(ledger: Ledger, path: Path, entry: SoundEntry) -> Ledger:
    """Record one row and write the ledger, which is checkpointed after every paid call."""
    grown = ledger.updated(entry)
    grown.write(path)
    return grown


def _ask(
    run: Run, inputs: Inputs, item: Planned, digest: str, buy: Buy, paid: list[Buy], ask: Callable[[], bytes]
) -> bytes:
    """Send one paid request, and put its charge on the stream and in `paid` the moment the provider answered.

    The provider is paid when it answers, so the charge is written before anything that could fail
    writes the audio, and a host that keeps its own ledger records every request it paid for. The
    charge is `buy` at the bill the cost module reads, the same buy the run was priced at. A reply that
    broke after the request was sent may have been billed, and so may a request a Ctrl-C abandoned,
    because score asks on the caller's own thread and waits for nothing in flight. Either line is
    flagged possibly charged and its buy counts toward the ceiling alone.
    """
    try:
        audio_bytes = ask()
    except ProviderError as failure:
        if failure.possibly_charged:
            _possibly(run, inputs, item, digest, buy, paid)
        raise
    except KeyboardInterrupt:
        _possibly(run, inputs, item, digest, buy, paid)
        raise
    _charge(run, inputs, item, digest, buy)
    paid.append(buy)
    return audio_bytes


def _possibly(run: Run, inputs: Inputs, item: Planned, digest: str, buy: Buy, paid: list[Buy]) -> None:
    """Count a request the provider may have billed into the ceiling, and put its flagged line on the stream."""
    paid.append(replace(buy, certain=False))
    _charge(run, inputs, item, digest, buy, possibly=True)


def _charge(run: Run, inputs: Inputs, item: Planned, digest: str, buy: Buy, *, possibly: bool = False) -> None:
    """Put one request's charge on the stream, flagged when the provider only possibly billed it."""
    dollars = charge_of(inputs, buy) or 0.0
    run.emit(
        SoundCharged,
        name=item.name,
        kind=item.kind,
        digest=digest,
        seconds=buy.seconds,
        dollars=dollars,
        possibly_charged=possibly,
    )


def _buy_sound(
    run: Run,
    inputs: Inputs,
    client: SoundProvider,
    item: Planned,
    ledger: Ledger,
    path: Path,
    buy: Buy,
    paid: list[Buy],
) -> Ledger:
    """Buy one ambience bed or one effect, write it, and record what it was bought with and how long it runs.

    The row is written before the audio is measured, because the sound is paid for whatever the
    measurement says, and a run that found no row would buy it again.
    """
    request = item.requests[0]
    output_format = inputs.settings.score.output_format
    audio_bytes = _ask(
        run, inputs, item, item.digest, buy, paid, lambda: client.effect(request, output_format=output_format)
    )
    replace_all({item.out: audio_bytes})
    run.wrote(item.out)
    run.wrote(path)
    ledger = _keep(ledger, path, _entry(inputs, item, item.digest))
    return _keep(ledger, path, _entry(inputs, item, item.digest, seconds=ffmpeg.probe_duration(item.out)))


def _entry(
    inputs: Inputs, item: Planned, digest: str, parts: Sequence[str] = (), *, seconds: float | None = None
) -> SoundEntry:
    """One item's ledger row, which carries no length until its audio is whole and measured.

    A row whose audio is still being bought carries `UNFINISHED_DIGEST`, which matches no request, so
    a run stopped half way through buys the rest rather than keeping a piece that was never joined.
    """
    return SoundEntry(
        name=item.name,
        kind=item.kind,
        digest=digest,
        file=inputs.relative(item.out),
        seconds=seconds,
        parts=tuple(parts),
        request=item.request,
    )


def _part_digests(item: Planned) -> list[str]:
    """The digest of each request the music sends, in part order, which is what its row lists once bought."""
    return [request_digest(item.endpoint, body) for body in item.bodies]


def _whole(inputs: Inputs, item: Planned) -> SoundEntry:
    """The row of a piece joined from every part, measured, which only a join that finished is given."""
    return _entry(inputs, item, item.digest, _part_digests(item), seconds=ffmpeg.probe_duration(item.out))


def _buy_music(
    run: Run,
    inputs: Inputs,
    client: SoundProvider,
    item: Planned,
    ledger: Ledger,
    path: Path,
    *,
    held: frozenset[int],
    buys: Sequence[Buy],
    paid: list[Buy],
) -> tuple[Ledger, bool]:
    """Buy every part of the music the run was priced for, join them, and record each part as it is paid for.

    The parts a run keeps are decided when it is priced, as `held`, and this buys every other one, at
    the `buys` it was priced at in part order, and never asks the disk again, so it buys nothing the
    run was not approved for. The ledger is written after every part bought, so a run that is stopped
    half way through a long piece keeps what it has already bought and asks only for the rest. A part
    still to buy is listed under `UNFINISHED_DIGEST` and a held one under its own digest wherever it
    sits, so a run stopped before an early part never forgets a later one it holds. Only the parts
    bought by this run are charged, each into `paid` as it is.

    A held part that is gone since the run was priced is left for the next run, which prices and buys
    it. Then the piece is not joined, its ledger row stays unfinished, an older piece joined before
    is removed so the film never plays it, and a `SOUND_MISSING` finding names the part. The last of
    the three values says whether that happened.
    """
    bought = _part_digests(item)
    digests = [digest if index in held else UNFINISHED_DIGEST for index, digest in enumerate(bought)]
    gone: list[Path] = []
    priced = iter(buys)
    for index, (request, part) in enumerate(zip(item.requests, item.parts, strict=True)):
        run.check()
        if index in held and part.is_file():
            run.note(f"{part.name} was bought before and its request is unchanged, so this run keeps it.")
        elif index in held:
            gone.append(part)
        else:
            asked = partial(client.music, request, output_format=inputs.settings.score.output_format)
            audio_bytes = _ask(run, inputs, item, bought[index], next(priced), paid, asked)
            replace_all({part: audio_bytes})
            run.wrote(part)
            digests[index] = bought[index]
            ledger = _keep(ledger, path, _entry(inputs, item, UNFINISHED_DIGEST, digests))
    if gone:
        item.out.unlink(missing_ok=True)
        run.found(
            judge(
                Code.SOUND_MISSING,
                f"{_named(item)} is not whole, because {gone[0].name} was kept when this run was priced and is gone "
                "now, so this run did not buy it unpriced. Buying it with `decktalk score --spend` asks for "
                f"{_to_buy(ledger, item, replace=False):g} seconds of audio.",
                _missing(inputs, item),
                stage=Stage.SCORE,
            )
        )
        return ledger, True
    _join(run, inputs, item)
    run.wrote(path)
    return _keep(ledger, path, _whole(inputs, item)), False


def _bought(
    run: Run,
    inputs: Inputs,
    client: SoundProvider,
    item: Planned,
    ledger: Ledger,
    path: Path,
    *,
    held: frozenset[int],
    covered: tuple[int, ...],
    paid: list[Buy],
) -> tuple[Ledger, SoundItem]:
    """Buy one item the run was priced for, with its row, which is planned when not whole, and its charges in `paid`."""
    buys = _buys([item], {item.name: held}, covered=covered)
    if item.kind is not SoundKind.MUSIC:
        ledger = _buy_sound(run, inputs, client, item, ledger, path, buys[0], paid)
    else:
        ledger, broken = _buy_music(run, inputs, client, item, ledger, path, held=held, buys=buys, paid=paid)
        if broken:
            return ledger, _row(inputs, item, SoundOutcome.PLANNED, None)
    bought = ledger.of(item.name)
    return ledger, _row(inputs, item, SoundOutcome.GENERATED, bought.seconds if bought else None)


def _join(run: Run, inputs: Inputs, item: Planned) -> None:
    """Join the kept parts of the music into the one piece the mix plays, which spends nothing."""
    cfg = inputs.settings.score.music
    item.out.parent.mkdir(parents=True, exist_ok=True)
    audio.crossfade_join(list(item.parts), item.out, crossfade_seconds=cfg.crossfade_seconds, bitrate=cfg.bitrate)
    run.wrote(item.out)


def _row(inputs: Inputs, item: Planned, outcome: SoundOutcome, seconds: float | None) -> SoundItem:
    """One item as the result reports it, whose file is named only once it is really there."""
    return SoundItem(
        name=item.name,
        kind=item.kind,
        outcome=outcome,
        prompt=item.prompt,
        seconds=seconds,
        file=inputs.relative(item.out) if item.out.is_file() else None,
    )


def _rejoined(run: Run, inputs: Inputs, item: Planned, ledger: Ledger, path: Path) -> tuple[Ledger, SoundItem]:
    """Join again a piece whose every part is held, and record it, which no run needs leave to do.

    Only the join moved, as when `crossfade_seconds` changed or a run stopped before it joined, so
    nothing is bought, and leaving the older piece in place would mix a join the project no longer asks for.
    """
    _join(run, inputs, item)
    run.wrote(path)
    entry = _whole(inputs, item)
    return _keep(ledger, path, entry), _row(inputs, item, SoundOutcome.KEPT, entry.seconds)


def _kept(
    run: Run, inputs: Inputs, item: Planned, ledger: Ledger, path: Path, *, rejoin: bool
) -> tuple[Ledger, SoundItem]:
    """One item this run buys nothing for, with the music joined again when its join moved or the piece is gone."""
    if rejoin:
        return _rejoined(run, inputs, item, ledger, path)
    if unjoined(item):
        _join(run, inputs, item)
    entry = ledger.of(item.name)
    return ledger, _row(inputs, item, SoundOutcome.KEPT, entry.seconds if entry else None)


def _named(item: Planned) -> str:
    """How a sentence names one item, which is its kind alone when the kind is also its name."""
    return f"the {item.kind.value}" if item.name == item.kind.value else f"the {item.kind.value} {item.name}"


def score_files(inputs: Inputs) -> frozenset[Path]:
    """Every file this stage would write, which is what a mix that finds one absent knows it has not bought yet.

    A file the project names and this stage never writes is the author's own, so its absence is a
    `FILE_MISSING` error, while one of these is only unbought and plays silence under `SOUND_MISSING`.
    """
    return frozenset(item.out for item in plan_items(inputs))


def _missing(inputs: Inputs, item: Planned) -> Location:
    """Where a planned item that nobody has bought sits, which is the file a mix would look for."""
    return Location(where=item.name, file=inputs.relative(item.out))


def _unfinished(run: Run, inputs: Inputs, items: Sequence[Planned], path: Path, before: Ledger) -> None:
    """Mark every item a stopped replacing run did not finish as unfinished, so a later run knows which they are.

    A row still unfinished matches no request, so a run without `replace_score` buys that item and
    keeps the ones replaced. This runs only once the stopped run has paid for something, because a
    run that never reached the service replaced nothing and must leave every bought sound as it was.
    The ledger is read again from disk, which holds the parts of a piece the run stopped inside, and
    a row already unfinished is left alone so those parts are kept. `before` is the ledger as it was
    when the run reached the item it stopped inside, and a row that differs from it was written by
    this run for a sound it had paid for, such as one that could not be measured, so it is kept too.
    """
    ledger = Ledger.read(path) or Ledger()
    for item in items:
        row = ledger.of(item.name)
        if row is None or (row.digest != UNFINISHED_DIGEST and row == before.of(item.name)):
            ledger = _keep(ledger, path, _entry(inputs, item, UNFINISHED_DIGEST))
    run.wrote(path)


def _unbought(run: Run, inputs: Inputs, planned: Sequence[Planned], rows: Sequence[SoundItem], ledger: Ledger) -> None:
    """Judge every item a run that bought nothing left planned with no audio, which plays silence in the film."""
    for item, row in zip(planned, rows, strict=True):
        if row.outcome is SoundOutcome.PLANNED and not item.out.is_file():
            run.found(
                judge(
                    Code.SOUND_MISSING,
                    f"{_named(item)} is not bought yet, so the film plays silence where it would be. Buying it "
                    f"with `decktalk score --spend` asks for {_to_buy(ledger, item, replace=False):g} seconds of "
                    "audio.",
                    _missing(inputs, item),
                    stage=Stage.SCORE,
                )
            )


def _carrying(
    refusal: DeckTalkError,
    run: Run,
    inputs: Inputs,
    rows: Sequence[SoundItem],
    charged: Sequence[Buy],
    *,
    replacing: bool = False,
) -> DeckTalkError:
    """The refusal a score stopped on, carrying what the run paid or may have paid, by the rule build uses.

    A refusal that bought nothing, including every one of a run that may not spend, carries nothing and
    reads as any other. A request sent at a rate of zero was still sent, so it is carried too. A run
    stopped while it replaced the score says how to finish, because the flag would buy every item again.
    """
    if replacing:
        refusal.hint = f"{refusal.hint} {RESUME_A_REPLACE}" if refusal.hint else RESUME_A_REPLACE
    if charged:
        spent = cost_of(inputs, charged, state=CostState.CHARGED)
        refusal.result = run.result(
            ScoreResult, ok=False, error=ErrorInfo.of(refusal), spend=run.spend, items=tuple(rows), cost=spent
        )
    return refusal


RESUME_A_REPLACE = "Leave out --replace-score when you do, so only what this run did not replace is bought."
"""What a refusal of a run that was replacing the score adds to its hint, because the flag buys every item again."""


def score(
    inputs: Inputs,
    run: Run,
    *,
    only: Sequence[int] | None = None,
    replace_score: bool = False,
) -> ScoreResult:
    """Compose the music, the ambience bed and the effects this project describes.

    A run that may not spend reports what it would ask for and buys nothing, which is the plan an
    author reads before approving a cost. `replace_score` is the one way a bought sound is bought
    again: a run that may spend buys every item it selects again, and one that may not keeps every
    item on disk, because it has nothing to replace a bought sound with.

    The one judgement this stage makes is `SOUND_MISSING`, for an item that is still only planned,
    which is a warning because the film is still made with silence where the item would play. A
    request the service refuses raises `PROVIDER`, so a run that returns has nothing else to judge.
    """
    keeps = wanted(inputs, only)
    planned = [item for item in plan_items(inputs) if keeps(item)]
    path = inputs.workspace.ledger_path
    ledger = Ledger.read(path) or Ledger()
    replace = run.spend and replace_score
    stale_items = [item for item in planned if replace or stale(ledger, item)]
    held = {item.name: _held(ledger, item, replace=replace) for item in stale_items}
    joinable = {item.name for item in stale_items if item.parts and len(held[item.name]) == len(item.parts)}
    fresh = {item.name for item in stale_items} - joinable
    covered = _covered(inputs, only)
    to_buy = _buys(stale_items, held, covered=covered)
    estimate = cost_of(inputs, to_buy)
    buying = bool(to_buy) and run.spend
    rows: list[SoundItem] = []
    charged: list[Buy] = []
    client: SoundProvider | None = None
    try:
        # One handler from the approval to the result, so an interrupt anywhere in the stage is
        # `Cancelled` and carries every charge the run made.
        if buying:
            run.approve(estimate)
            client = client_for(run, inputs)
        for done, item in enumerate(planned):
            run.check()
            run.progress(Stage.SCORE, done=done, total=len(planned), unit=Unit.SCORE_ITEM, label=item.name)
            if item.name not in fresh:
                ledger, row = _kept(run, inputs, item, ledger, path, rejoin=item.name in joinable)
            elif client is None:
                row = _row(inputs, item, SoundOutcome.PLANNED, None)
            else:
                ledger, row = _bought(
                    run, inputs, client, item, ledger, path, held=held[item.name], covered=covered, paid=charged
                )
            rows.append(row)
        run.progress(Stage.SCORE, done=len(planned), total=len(planned), unit=Unit.SCORE_ITEM, label="score")
        if not planned:
            run.note("The project declares no score for this run, so there is nothing to generate.", level=Level.INFO)
        if not buying:
            # A run that bought said why an item it could not finish is missing, so only an unbought item is said here.
            _unbought(run, inputs, planned, rows, ledger)
        cost = cost_of(inputs, charged, state=CostState.CHARGED) if buying else estimate
        return run.result(ScoreResult, spend=run.spend, items=tuple(rows), cost=cost)
    except HALTS as failure:
        replacing = replace and bool(charged)
        if replacing:
            _unfinished(run, inputs, planned[len(rows) :], path, ledger)
        refusal = _carrying(as_refusal(failure), run, inputs, rows, charged, replacing=replacing)
        if refusal is failure:
            raise
        raise refusal from failure


__all__ = [
    "AMBIENCE_NAME",
    "MUSIC_NAME",
    "Planned",
    "client_for",
    "music_requests",
    "plan_items",
    "price",
    "score_files",
    "sound_request",
    "score",
    "ready",
    "stale",
    "unjoined",
    "wanted",
]
