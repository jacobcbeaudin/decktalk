"""The replies ElevenLabs really sent, held against the adapters that read them and the stage that judges them.

`tests/data/elevenlabs/` carries reply bodies captured byte for byte from the service, each beside
the request that bought it, and its README says when they were captured and how to refresh them. A
reply written by hand holds what its author believed the service sends. These hold what it sends,
which is how they catch a rule that is true of the canned shape and false of the real one: the
service stretches the closing punctuation of a reply over the silence that runs to the end of the
audio, and a word timed to its last character then claims that silence.

Nothing here reaches the service. Each request goes to a stand-in for the socket, which answers with
the recorded bytes, so the adapters and the parser are the real ones. The tests that measure the
audio run the real ffmpeg and are marked for it.
"""

from __future__ import annotations

import base64
import io
import json
import re
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from decktalk.findings import Code, Severity
from decktalk.media import audio, ffmpeg
from decktalk.results import SoundKind, Word
from decktalk.secret import Secret
from decktalk.settings import NarrationConfig
from decktalk.speech import PROVIDERS, PUNCT, Piece, Speech, SpeechContext, SpeechRequest, canonical_text
from decktalk.speech import http as speech_http
from decktalk.speech.elevenlabs import NAME, ElevenLabs
from decktalk.speech.sound import SoundContext, SoundRequest
from decktalk.speech.sound.elevenlabs import ElevenLabsSound
from decktalk.stages.narrate import narrate
from decktalk.stages.narrate.takes import WORD_PAST_SOUND_SECONDS
from support.paths import DATA
from support.projects import load_project
from support.runs import a_run
from support.speech import NoSecrets

RECORDED = DATA / "elevenlabs"
"""Where the recorded replies live, each `NAME.reply.*` beside the `NAME.request.json` that bought it."""

BASE = "https://api.elevenlabs.io/v1"
"""The base the requests were sent to, which the recorded endpoints are written under."""

VOICE = "VOICE_ID"
"""What stands where the voice id was in every recorded endpoint, because the account's own id is not kept."""

SPEECH = {
    "short": "speech-92016-01",
    "two-paragraphs-long": "speech-91662-01",
    "number": "speech-91662-02",
    "less-than": "speech-91662-03",
    "plosive-end": "speech-92016-03",
    "sibilant-end": "speech-92016-04",
    "question": "speech-91662-05",
    "timed-pause": "speech-92016-06",
}
"""Every recorded speech reply by what its text is there to prove."""

SOUND = "sound-sound-generation-94560-02"
"""The one recorded sound reply, a half second effect."""

BREAK = re.compile(r'(.*) <break time="([0-9.]+)s" />', re.DOTALL)
"""One paragraph of a recorded text that ends on a timed pause, as the canonical text writes it."""

BREAK_TAG = re.compile(r"<break\b[^>]*>")


def request_of(name: str) -> dict[str, Any]:
    """The recorded request that bought one reply, as its sidecar holds it."""
    return json.loads((RECORDED / f"{name}.request.json").read_text(encoding="utf-8"))


def reply_bytes(name: str) -> bytes:
    """One recorded reply exactly as the service sent it."""
    (path,) = RECORDED.glob(f"{name}.reply.*")
    return path.read_bytes()


def pieces_of(text: str) -> tuple[Piece, ...]:
    """The pieces a recorded text was written from: one per paragraph, with the timed pause after it."""
    pieces = []
    for paragraph in text.split("\n\n"):
        paused = BREAK.fullmatch(paragraph)
        pieces.append(Piece(paused.group(1), float(paused.group(2))) if paused else Piece(paragraph))
    return tuple(pieces)


def written_words(text: str) -> list[str]:
    """Every word a recorded text asks the voice for, read from the text and never from the parser under test."""
    tokens = (token.strip(PUNCT) for token in BREAK_TAG.sub(" ", text).split())
    return [token for token in tokens if token]


class Answer(io.BytesIO):
    status = 200


def answering(monkeypatch: pytest.MonkeyPatch, replies: dict[str, bytes]) -> list[dict[str, Any]]:
    """Answer each request with the reply recorded for its text, and give back what was sent."""
    sent: list[dict[str, Any]] = []

    def urlopen(request: urllib.request.Request, *, timeout: float) -> Answer:  # noqa: ARG001  (the signature urllib calls)
        assert isinstance(request.data, bytes)
        body = json.loads(request.data)
        sent.append({"url": request.full_url, "body": body})
        return Answer(replies[body["text"]])

    monkeypatch.setattr(speech_http, "urlopen", urlopen)
    return sent


def spoken(name: str, monkeypatch: pytest.MonkeyPatch) -> tuple[Speech, dict[str, Any]]:
    """What the real adapter makes of one recorded reply, asked the way the recorded request asked."""
    recorded = request_of(name)
    body = recorded["request_body"]
    sent = answering(monkeypatch, {body["text"]: reply_bytes(name)})
    context = SpeechContext(secrets=NoSecrets(), base_url=BASE, context_characters=5000, speech_timeout_seconds=1)
    request = SpeechRequest(
        pieces=pieces_of(body["text"]),
        voice_id=VOICE,
        model=body["model_id"],
        voice_settings=body["voice_settings"],
        output_format=recorded["query"].removeprefix("output_format="),
        previous_text=body.get("previous_text"),
        next_text=body.get("next_text"),
    )
    speech = ElevenLabs(context, Secret("not-a-key", "ELEVENLABS_API_KEY")).speak(request)
    (asked,) = sent
    return speech, asked


def words_of(name: str, monkeypatch: pytest.MonkeyPatch) -> tuple[Word, ...]:
    speech, _ = spoken(name, monkeypatch)
    assert speech.words is not None
    return speech.words


# ---- the files themselves -----------------------------------------------------------------------


def test_every_recorded_file_is_one_of_a_pair_this_file_names() -> None:
    """A reply nobody reads proves nothing, and a reply with no request cannot be asked for again."""
    held = sorted(path.name for path in RECORDED.iterdir() if path.name != "README.md")
    named = sorted(
        [f"{name}.{part}.json" for name in SPEECH.values() for part in ("reply", "request")]
        + [f"{SOUND}.reply.mp3", f"{SOUND}.request.json"]
    )
    assert held == named


@pytest.mark.parametrize("path", sorted(RECORDED.iterdir()), ids=lambda path: path.name)
def test_no_recorded_file_carries_a_credential_or_a_voice_id(path: Path) -> None:
    """The files are public, so a key, a header that carries one and the account's voice id never reach them."""
    held = path.read_bytes()
    assert not re.search(rb"(?i)authorization|bearer |sk_[0-9a-f]{16}", held)
    assert not re.search(rb'(?i)xi-api-key"\s*:', held)
    if path.name.endswith(".request.json"):
        recorded = json.loads(held)
        assert recorded["request_headers_sent"][0] == "xi-api-key (value not saved)"
        assert "/text-to-speech/" not in recorded["endpoint"] or f"/{VOICE}/" in recorded["endpoint"]


@pytest.mark.parametrize("name", SPEECH.values(), ids=SPEECH.keys())
def test_a_recorded_reply_has_the_shape_the_service_sends(name: str) -> None:
    reply = json.loads(reply_bytes(name))
    assert sorted(reply) == ["alignment", "audio_base64", "normalized_alignment", "quality_check"]
    columns = reply["alignment"]
    assert len(columns["characters"]) == len(columns["character_start_times_seconds"])
    assert len(columns["characters"]) == len(columns["character_end_times_seconds"])
    assert "".join(columns["characters"]) == request_of(name)["request_body"]["text"]


# ---- the adapter over each reply ---------------------------------------------------------------


@pytest.mark.parametrize("name", SPEECH.values(), ids=SPEECH.keys())
def test_the_adapter_still_sends_the_request_that_was_recorded(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """A reply is only evidence for the request that bought it, so the adapter must still write that request."""
    recorded = request_of(name)
    assert canonical_text(pieces_of(recorded["request_body"]["text"])) == recorded["request_body"]["text"]
    speech, asked = spoken(name, monkeypatch)
    assert asked["url"] == f"{BASE}{recorded['endpoint'].removeprefix('/v1')}?{recorded['query']}"
    assert asked["body"] == recorded["request_body"]
    assert speech.audio == base64.b64decode(json.loads(reply_bytes(name))["audio_base64"])


@pytest.mark.parametrize("name", SPEECH.values(), ids=SPEECH.keys())
def test_every_word_of_the_request_comes_back_in_order_with_a_span(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    words = words_of(name, monkeypatch)
    assert [word.word for word in words] == written_words(request_of(name)["request_body"]["text"])
    assert all(word.start <= word.end for word in words)
    starts = [word.start for word in words]
    assert starts == sorted(starts)


def test_a_bracket_the_script_wrote_drops_no_word(monkeypatch: pytest.MonkeyPatch) -> None:
    """The service spells `<` back as a character of its own, and every word after it is still there."""
    words = [word.word for word in words_of(SPEECH["less-than"], monkeypatch)]
    assert words == ["If", "x", "<", "10", "we", "stop", "Otherwise", "we", "carry", "on"]


def test_a_timed_pause_is_not_a_word_and_is_not_given_to_the_word_before_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """The break tag stands for a second and a half of silence, which the word before it does not span."""
    words = words_of(SPEECH["timed-pause"], monkeypatch)
    assert [word.word for word in words] == ["One", "thing", "first", "Then", "the", "other", "thing"]
    first, then = words[2], words[3]
    assert then.start - first.end > 1.0


@pytest.mark.parametrize("name", SPEECH.values(), ids=SPEECH.keys())
def test_the_last_word_ends_on_its_last_letter_and_not_on_the_end_of_the_reply(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reply's last character is punctuation, stretched to the end of the audio, and is no part of the word."""
    columns = json.loads(reply_bytes(name))["alignment"]
    letters = [at for at, character in enumerate(columns["characters"]) if character.isalnum()]
    last = words_of(name, monkeypatch)[-1]
    assert last.end == round(columns["character_end_times_seconds"][letters[-1]], 3)
    assert last.end < columns["character_end_times_seconds"][-1]


# ---- the audio each reply carries ------------------------------------------------------------


def take_of(name: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, tuple[Word, ...]]:
    """One recorded reply's audio on disk, as a take is, and the words the adapter read beside it."""
    speech, _ = spoken(name, monkeypatch)
    assert speech.words is not None
    take = tmp_path / f"{name}.mp3"
    take.write_bytes(speech.audio)
    return take, speech.words


@pytest.mark.media
@pytest.mark.parametrize("name", SPEECH.values(), ids=SPEECH.keys())
def test_the_last_word_ends_inside_the_audio_and_near_where_its_sound_ends(
    name: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A word timed to the reply's last character runs up to 0.64 s past the sound on these takes, and this fails."""
    take, words = take_of(name, monkeypatch, tmp_path)
    levels = NarrationConfig()
    sound_end = audio.sound_end(
        take, noise_dbfs=levels.sound_end_noise_dbfs, min_run_seconds=levels.sound_end_min_run_seconds
    )
    assert sound_end > 0
    assert words[-1].end <= ffmpeg.probe_duration(take)
    assert words[-1].end - sound_end <= WORD_PAST_SOUND_SECONDS


SECTION = """
[[section]]
number = {number}
page = "deck/index.html"
scene = "{number}"
"""

PROJECT = """
[project]
name = "recorded"

[voices.narrator]
provider = "elevenlabs"
id = "VOICE_ID"

[elevenlabs]
model = "eleven_multilingual_v2"
dollars_per_1000_characters = 0.30
"""


def as_script(texts: list[str]) -> str:
    """A script whose section N is recorded text N, with each timed pause written as the script writes one."""
    sections = []
    for number, text in enumerate(texts, start=1):
        paragraphs = []
        for piece in pieces_of(text):
            paragraphs.append(piece.text)
            if piece.pause is not None:
                paragraphs.append(f"[pause {piece.pause:g}]")
        sections.append(f"## {number}. Recorded\n\n" + "\n\n".join(paragraphs) + "\n")
    return "\n".join(sections)


@pytest.mark.media
def test_narrate_judges_no_recorded_take_silent_or_cut(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Every recorded take is an honest one, so a run that buys them all passes and reports no word cut.

    This is the whole path a voiced build takes through `narrate`: the real adapter, the real take on
    disk, the real measurement of where its sound ends, and the judgement made from the two.
    """
    texts = [request_of(name)["request_body"]["text"] for name in SPEECH.values()]
    replies = {text: reply_bytes(name) for text, name in zip(texts, SPEECH.values(), strict=True)}
    sent = answering(monkeypatch, replies)
    toml = PROJECT + "".join(SECTION.format(number=number) for number in range(1, len(texts) + 1))
    inputs = load_project(tmp_path, toml, script=as_script(texts), environ={"ELEVENLABS_API_KEY": "not-a-key"})
    run = a_run(tmp_path, spend=True, speech_providers={NAME: PROVIDERS[NAME]}, ELEVENLABS_API_KEY="not-a-key")
    result = narrate(inputs, run)
    assert sorted(asked["body"]["text"] for asked in sent) == sorted(texts)
    assert result.ok
    assert not [found for found in result.findings if found.severity is Severity.ERROR]
    assert not [found for found in result.findings if found.code in (Code.TAKE_SILENT, Code.TAKE_WORD_CUT)]
    rows = inputs.takes(required=True).sections
    assert all(row.voiced and row.sound_seconds > 0 for row in rows)


def first_sound(take: Path, levels: NarrationConfig) -> float:
    """Where the first sample of a take louder than the noise level sits, read off its samples and no scan."""
    rate = 44100
    floor = audio.FULL_SCALE * audio.gain(levels.sound_end_noise_dbfs)
    samples = audio.pcm_span(take, 0.0, 1.0, sample_rate=rate)
    return next(at for at, sample in enumerate(samples) if abs(sample) > floor) / rate


@pytest.mark.media
def test_every_recorded_take_plays_its_first_word_from_where_its_sound_starts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The service stamps every first word at 0 and these takes sound up to 0.18 s later, where a cue would be early.

    The words are read the way a cue, a caption and `decktalk words` read them, after a run that buys
    every recorded take. A silence shorter than `[narration] sound_end_min_run_seconds` is no silence
    to the scan, so a first word may sit that far before the first loud sample and no further.
    """
    texts = [request_of(name)["request_body"]["text"] for name in SPEECH.values()]
    replies = {text: reply_bytes(name) for text, name in zip(texts, SPEECH.values(), strict=True)}
    answering(monkeypatch, replies)
    toml = PROJECT + "".join(SECTION.format(number=number) for number in range(1, len(texts) + 1))
    inputs = load_project(tmp_path, toml, script=as_script(texts), environ={"ELEVENLABS_API_KEY": "not-a-key"})
    run = a_run(tmp_path, spend=True, speech_providers={NAME: PROVIDERS[NAME]}, ELEVENLABS_API_KEY="not-a-key")
    assert narrate(inputs, run).ok
    levels = inputs.settings.narration
    rows = inputs.takes(required=True).sections
    assert len(rows) == len(SPEECH)
    late = []
    for row in rows:
        sounds = first_sound(inputs.take_places.find(row.digest).audio, levels)
        sent = inputs.timed_words_of(row).words
        heard = inputs.take_words_of(row).words
        assert sent[0].start == 0.0
        assert all(word.start <= word.end for word in heard)
        assert heard[1:] == sent[1:] or heard[1:-1] == sent[1:-1]
        assert abs(heard[0].start - sounds) <= levels.sound_end_min_run_seconds
        assert inputs.words(row.section).words[0].start == round(row.lead_seconds + heard[0].start, 3)
        late.append(heard[0].start)
    # Seven of the eight open on a silence long enough to scan, so the rule is exercised and not only allowed.
    assert sum(start > levels.sound_end_min_run_seconds for start in late) == len(SPEECH) - 1


# ---- the sound reply ---------------------------------------------------------------------------


def bought(monkeypatch: pytest.MonkeyPatch) -> tuple[bytes, dict[str, Any]]:
    """What the real sound adapter hands back for the recorded effect, asked the way the recorded request asked."""
    recorded = request_of(SOUND)
    body = recorded["request_body"]
    sent = answering(monkeypatch, {body["text"]: reply_bytes(SOUND)})
    context = SoundContext(secrets=NoSecrets(), base_url=BASE, timeout_seconds=1)
    request = SoundRequest(
        kind=SoundKind.EFFECT,
        prompt=body["text"],
        seconds=body["duration_seconds"],
        model=body["model_id"],
        influence=body["prompt_influence"],
    )
    provider = ElevenLabsSound(context, Secret("not-a-key", "ELEVENLABS_API_KEY"))
    audio_bytes = provider.effect(request, output_format=recorded["query"].removeprefix("output_format="))
    (asked,) = sent
    return audio_bytes, asked


def test_the_sound_adapter_hands_back_the_recorded_effect_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded = request_of(SOUND)
    effect, asked = bought(monkeypatch)
    assert effect == reply_bytes(SOUND)
    assert asked["url"] == f"{BASE}{recorded['endpoint'].removeprefix('/v1')}?{recorded['query']}"
    assert asked["body"] == recorded["request_body"]


@pytest.mark.media
def test_the_recorded_effect_is_audio_of_the_length_that_was_asked_for(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    effect, _ = bought(monkeypatch)
    path = tmp_path / "effect.mp3"
    path.write_bytes(effect)
    assert ffmpeg.has_audio(path)
    assert ffmpeg.probe_duration(path) == pytest.approx(request_of(SOUND)["request_body"]["duration_seconds"], abs=0.1)
