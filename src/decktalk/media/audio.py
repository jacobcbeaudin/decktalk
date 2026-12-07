"""Audio work on top of ffmpeg, so nothing above this module spells an audio filter by hand.

The narration stages build silence, placeholder audio, padding and joins here, `assemble` measures and
corrects loudness here, and `verify` reads the samples of one span here. Every call goes through
`ffmpeg.run`, `ffmpeg.stderr` or `ffmpeg.raw`, each of which checks the return code, so a failed
edit says what ffmpeg said rather than leaving an empty file behind.

Every number a verdict depends on arrives as an argument. The sample rate comes from `[audio]`, the
two bounds that decide where a take starts and stops sounding come from `[narration]`, the click
level is the published number `verify.click_floor_dbfs` is derived from, and what is left here is a
fact about audio rather than a choice about a film.
"""

from __future__ import annotations

import array
import io
import math
import os
import re
import shutil
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from pydantic_core import from_json

from ..errors import ToolError
from ..settings import CLICK_LEVEL_DBFS, AudioConfig
from . import ffmpeg

SILENCE_END_TOLERANCE_SECONDS = 0.06
"""Truth: longer than one mp3 frame at every rate above 19.2 kHz, so it always covers encoder padding."""

MP3_FRAME_SAMPLES = 1152
"""Truth: the samples in one MPEG-1 Layer III frame."""

RMS_SILENCE_DBFS = -120.0
"""Truth: the level reported for a span that holds no sound at all."""

DECLICK_FADE_SECONDS = 0.02
"""Truth: under about five milliseconds a fade is itself a click, and over about fifty it is audible."""

CLICK_HZ = 1000
"""Truth: the centre of hearing, which is where a placeholder click is easiest to time by ear."""

CLICK_SECONDS = 0.008
"""Truth: short enough that a click reads as an event rather than as a tone."""

PCM_BYTES_PER_SAMPLE = 2
"""Truth: the width of one signed 16-bit sample, which is what the s16le calls below read and write."""

MONO = 1
"""Truth: the one channel an aligner is sent, which is all a word's timing needs."""

FULL_SCALE = 32767
"""Truth: the largest magnitude a sixteen bit sample can carry, which every level is measured against."""

DECIBEL_BASE = 10
"""Truth: a decibel is a base ten ratio, so a level becomes an amplitude through ten to a power."""

DECIBEL_DECADE = 20.0
"""Truth: twenty decibels is one decade of amplitude, which is what converts a level to a factor."""


def gain(level_db: float) -> float:
    """The amplitude factor one level in decibels asks for, which is what `volume` reads."""
    return DECIBEL_BASE ** (level_db / DECIBEL_DECADE)


def span(start: float, seconds: float) -> str:
    """The filter that keeps the audio between start and start + seconds, cut on the decoded samples.

    A measurement trims after decoding and never seeks the input. A seek ahead of an mp3 input opens
    the span on some 30 to 50 ms of silence, as measured on the pinned ffmpeg, and a cut is measured
    in a window about that long, so the level read there was far under the level the take holds.
    """
    return f"atrim=start={start:.3f}:duration={seconds:.3f}"


def rms_db(path: Path, start: float, seconds: float) -> float:
    """The RMS level in dBFS of the audio between start and start + seconds, never under `RMS_SILENCE_DBFS`."""
    err = ffmpeg.stderr(
        *ffmpeg.source(path), "-vn",
        "-af", f"{span(start, seconds)},astats=measure_perchannel=none:measure_overall=RMS_level", "-f", "null", "-",
    )  # fmt: skip
    m = re.findall(r"RMS level dB: (-?[0-9.]+|-inf)", err)
    if not m or m[-1] == "-inf":
        return RMS_SILENCE_DBFS
    # A decoder leaves dither far under any sound in a span that holds none, which reads as silence.
    return max(RMS_SILENCE_DBFS, float(m[-1]))


def sound_end(path: Path, *, noise_dbfs: float, min_run_seconds: float) -> float:
    """Where the sound in an audio file ends: the start of the silence that runs to its end, or its length.

    It reads the file and nothing else, so the same bytes always give the same answer. The container
    length includes the encoder padding, which decodes to nothing. For an mp3 that padding is up to
    about 50 ms, so silencedetect reports the last silence ending that far before the container end.
    A silence that ends within one audio frame or SILENCE_END_TOLERANCE_SECONDS of the end, whichever
    is longer, counts as running to the end, and where it starts is measured on the decoded audio,
    which the padding never reaches.

    `noise_dbfs` and `min_run_seconds` are `[narration] sound_end_noise_dbfs` and
    `sound_end_min_run_seconds`, because between them they place every cut in the film.
    """
    found = _silences(path, noise_dbfs=noise_dbfs, min_run_seconds=min_run_seconds)
    if found.starts and (len(found.ends) < len(found.starts) or found.ends[-1] >= found.closes):
        return round(found.starts[-1], 3)
    return round(found.duration, 3)


def sound_start(path: Path, *, noise_dbfs: float, min_run_seconds: float) -> float:
    """Where the sound in an audio file starts: the end of the silence it opens on, or 0 when it opens on sound.

    A voice can open a take on a moment of silence and still time its first word from the take's
    first sample, so the word is heard this much later than its time says. The silence is judged at
    the levels `sound_end` reads, so a take's first sound and its last are found by one rule, and a
    run under the noise level shorter than `min_run_seconds` is no silence, which leaves the start
    at 0. A file that holds no sound at all starts at 0 as well, which is where its sound ends.
    """
    found = _silences(path, noise_dbfs=noise_dbfs, min_run_seconds=min_run_seconds)
    if not found.starts or found.starts[0] > 0 or not found.ends or found.ends[0] >= found.closes:
        return 0.0
    return round(found.ends[0], 3)


class _Silences(NamedTuple):
    """Every silence silencedetect found in one file, with what says whether one runs to the file's end."""

    duration: float  # The container length, which includes the encoder padding.
    starts: list[float]
    ends: list[float]  # One shorter than `starts` when the last silence was still running at the end.
    closes: float  # A silence that ends at or past this second counts as running to the end of the file.


def _silences(path: Path, *, noise_dbfs: float, min_run_seconds: float) -> _Silences:
    """One silencedetect pass over a file, which `sound_start` and `sound_end` both read their answer from."""
    duration = ffmpeg.probe_duration(path)
    detect = f"silencedetect=noise={noise_dbfs}dB:d={min_run_seconds}"
    err = ffmpeg.stderr(*ffmpeg.source(path), "-af", detect, "-f", "null", "-")
    starts = [float(at) for at in re.findall(r"silence_start: (-?[0-9.]+)", err)]
    ends = [float(at) for at in re.findall(r"silence_end: ([0-9.]+)", err)]
    rate = re.search(r"Audio: [^\n]*?(\d+) Hz", err)
    frame = MP3_FRAME_SAMPLES / int(rate.group(1)) if rate and int(rate.group(1)) > 0 else 0.0
    return _Silences(duration, starts, ends, duration - max(SILENCE_END_TOLERANCE_SECONDS, frame))


def write_clicks(path: Path, duration: float, times: list[float], *, sample_rate: int, bitrate: str) -> None:
    """The audio of a placeholder: silence with a soft click at each word start.

    The clicks let `verify` measure the finished file's audio against its picture, and
    they make a silent draft reviewable for pacing. The samples are written to a hidden WAV of a name
    no other writer holds, beside `path`, and removed however the encode ends.
    """
    n = round(duration * sample_rate)
    samples = array.array("h", bytes(PCM_BYTES_PER_SAMPLE * n))
    amp = int(FULL_SCALE * gain(CLICK_LEVEL_DBFS))
    click = round(CLICK_SECONDS * sample_rate)
    # One click is drawn once and copied to every word start, cut where it would run off either end.
    template = array.array(
        "h",
        (
            int(amp * math.sin(math.pi * i / click) * math.sin(2 * math.pi * CLICK_HZ * i / sample_rate))
            for i in range(click)
        ),
    )
    for t in times:
        start = round(t * sample_rate)
        first, last = max(start, 0), min(start + click, n)
        if first < last:
            samples[first:last] = template[first - start : last - start]
    handle, name = tempfile.mkstemp(prefix=f".{path.stem}.", suffix=".clicks.wav", dir=path.parent)
    os.close(handle)
    wav = Path(name)
    try:
        with wave.open(str(wav), "wb") as fh:
            fh.setnchannels(1)
            fh.setsampwidth(PCM_BYTES_PER_SAMPLE)
            fh.setframerate(sample_rate)
            fh.writeframes(samples.tobytes())
        ffmpeg.run(*ffmpeg.source(wav), "-c:a", "libmp3lame", "-b:a", bitrate, str(path))
    finally:
        wav.unlink(missing_ok=True)


def pcm_span(path: Path, start: float, seconds: float, *, sample_rate: int) -> list[int]:
    """Mono 16-bit samples of the audio between start and start + seconds, at `[audio] sample_rate`."""
    out = ffmpeg.raw(
        *ffmpeg.source(path), "-vn", "-af", span(start, seconds),
        "-ac", "1", "-ar", str(sample_rate), "-f", "s16le", "-",
    )  # fmt: skip
    samples = array.array("h")
    samples.frombytes(out[: len(out) - len(out) % PCM_BYTES_PER_SAMPLE])
    return list(samples)


def wav(path: Path, *, sample_rate: int) -> bytes:
    """The whole take as a mono 16-bit WAV at `[audio] sample_rate`, which is what an aligner is sent.

    ffmpeg decodes the samples raw and the standard library wraps them, because a WAV ffmpeg writes to
    a pipe leaves its size fields unset, which a reader takes for audio that never ends.
    """
    pcm = ffmpeg.raw(*ffmpeg.source(path), "-vn", "-ac", str(MONO), "-ar", str(sample_rate), "-f", "s16le", "-")
    out = io.BytesIO()
    with wave.open(out, "wb") as sound:
        sound.setnchannels(MONO)
        sound.setsampwidth(PCM_BYTES_PER_SAMPLE)
        sound.setframerate(sample_rate)
        sound.writeframes(pcm[: len(pcm) - len(pcm) % PCM_BYTES_PER_SAMPLE])
    return out.getvalue()


@dataclass(frozen=True)
class Placement:
    """One file in a join: the silence before it, how much of it plays, and the silence after that."""

    path: Path
    lead: float = 0.0  # Seconds of silence before the file, in whole milliseconds.
    play: float | None = None  # Seconds of the file that play, to the sample. None plays all of it.
    tail: float = 0.0  # Seconds of silence after what plays, to the sample, and never the file's own bytes.


def concat_audio(parts: list[Placement], out: Path, *, bitrate: str, sample_rate: int) -> None:
    """Join audio files back to back, each placed by its `Placement`.

    A file plays for its `play` seconds and is cut there, fading out over its last
    DECLICK_FADE_SECONDS, and a file shorter than that is followed by silence up to it. A file that
    plays for no samples, such as a take whose sound end measured 0, is silence of its placed length.
    Its tail is silence after that, whatever the file holds past the cut. Where every file lands, and what sounds
    there, is therefore arithmetic over the placements and never depends on the files around it.
    """
    inputs = [arg for part in parts for arg in ffmpeg.source(part.path)]
    steps, shaped = [], set()
    for i, part in enumerate(parts):
        chain = []
        if part.play is not None:
            keep = round(part.play * sample_rate)
            fade = min(keep, round(DECLICK_FADE_SECONDS * sample_rate))
            whole = round((part.play + part.tail) * sample_rate)
            # A file that keeps no sample plays nothing, so it is silenced and held to its placed length
            # rather than faded over no samples, which afade refuses.
            shape = (
                [f"atrim=end_sample={keep}", f"afade=t=out:ss={keep - fade}:ns={fade}", f"apad=whole_len={whole}"]
                if keep
                else ["volume=0", f"apad=whole_len={whole}", f"atrim=end_sample={whole}"]
            )
            chain += [f"aresample={sample_rate}", *shape]
        elif part.tail > 0:
            chain += [f"aresample={sample_rate}", f"apad=pad_len={round(part.tail * sample_rate)}"]
        delay = round(part.lead * 1000)
        if delay > 0:
            chain.append(f"adelay=delays={delay}:all=1")
        if chain:
            steps.append(f"[{i}:a]{','.join(chain)}[l{i}];")
            shaped.add(i)
    pads = "".join(steps)
    labels = "".join(f"[l{i}]" if i in shaped else f"[{i}:a]" for i in range(len(parts)))
    ffmpeg.run(
        *inputs, "-filter_complex", f"{pads}{labels}concat=n={len(parts)}:v=0:a=1[a]",
        "-map", "[a]", "-c:a", "libmp3lame", "-b:a", bitrate, "-ar", str(sample_rate), str(out),
    )  # fmt: skip


def crossfade_join(parts: list[Path], out: Path, *, crossfade_seconds: float, bitrate: str) -> None:
    if len(parts) == 1:
        shutil.copyfile(parts[0], out)
        return
    inputs = [arg for part in parts for arg in ffmpeg.source(part)]
    chain, prev = "", "[0:a]"
    for i in range(1, len(parts)):
        label = "[a]" if i == len(parts) - 1 else f"[m{i}]"
        chain += f"{prev}[{i}:a]acrossfade=d={crossfade_seconds}:c1=tri:c2=tri{label};"
        prev = label
    ffmpeg.run(
        *inputs, "-filter_complex", chain.rstrip(";"),
        "-map", "[a]", "-c:a", "libmp3lame", "-b:a", bitrate, str(out),
    )  # fmt: skip


@dataclass(frozen=True)
class Loudness:
    """What one loudnorm pass measured about a file, before anything is corrected.

    A silent file has no loudness, which loudnorm spells as -inf and this record keeps as -inf.
    """

    i: float
    tp: float
    lra: float
    thresh: float
    offset: float


def measure_loudness(path: Path, target: AudioConfig) -> Loudness:
    """What one loudnorm pass reads of a file's audio, measured against the loudness `[audio]` masters to."""
    graph = f"loudnorm=I={target.target_lufs}:TP={target.true_peak_max_dbtp}:LRA={target.range_max_lu}"
    err = ffmpeg.stderr(
        *ffmpeg.source(path), "-map", "0:a", "-af", f"{graph}:print_format=json", "-f", "null", "-",
    )  # fmt: skip

    # loudnorm prints its measurement as the last JSON object on stderr, with every number a string.
    try:
        read = from_json(err[err.rindex("{") : err.rindex("}") + 1])
    except ValueError as exc:
        raise ToolError(f"loudnorm printed no measurement for {path.name}.") from exc
    return Loudness(
        i=float(read["input_i"]),
        tp=float(read["input_tp"]),
        lra=float(read["input_lra"]),
        thresh=float(read["input_thresh"]),
        offset=float(read["target_offset"]),
    )
