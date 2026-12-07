"""Where a take stops sounding, which is what places every take in the narration track."""

from __future__ import annotations

import io
import wave
from pathlib import Path

import pytest

from decktalk.errors import ToolError
from decktalk.media import audio, ffmpeg
from decktalk.settings import AudioConfig
from support.media_cards import write_tone_with_tail

# What `[narration] sound_end_noise_dbfs` and `sound_end_min_run_seconds` default to, which is what
# a project that has tuned neither of them hands this module.
NOISE_DBFS = -35.0
MIN_RUN_SECONDS = 0.05


def ends(path: Path) -> float:
    """Where the sound ends, at the two bounds a project that tuned nothing would pass."""
    return audio.sound_end(path, noise_dbfs=NOISE_DBFS, min_run_seconds=MIN_RUN_SECONDS)


def test_sound_end_counts_a_silence_ending_0_0502_s_before_the_end_as_running_to_it(monkeypatch):
    """The numbers of the demo's 08-the-edit.mp3, whose last silence ends in the encoder padding."""
    detect = (
        "  Stream #0:0: Audio: mp3 (mp3float), 44100 Hz, mono, fltp, 128 kb/s\n"
        "[silencedetect @ 0x1] silence_start: 13.914717\n"
        "[silencedetect @ 0x1] silence_end: 13.974331 | silence_duration: 0.0596145\n"
        "[silencedetect @ 0x1] silence_start: 14.380816\n"
        "[silencedetect @ 0x1] silence_end: {end} | silence_duration: 1.320998\n"
    )
    monkeypatch.setattr(ffmpeg, "probe_duration", lambda path: 15.752)
    monkeypatch.setattr(ffmpeg, "stderr", lambda *args: detect.format(end=15.701814))
    assert ends(Path("08-the-edit.mp3")) == 14.381
    monkeypatch.setattr(ffmpeg, "stderr", lambda *args: detect.format(end=15.5))  # sound after the silence
    assert ends(Path("08-the-edit.mp3")) == 15.752
    # At 8 kHz one mp3 frame lasts 0.144 s, longer than the fixed tolerance.
    low = detect.replace("44100 Hz", "8000 Hz").format(end=15.62)
    monkeypatch.setattr(ffmpeg, "stderr", lambda *args: low)
    assert ends(Path("08-the-edit.mp3")) == 14.381
    # A silence silencedetect never closed runs to the end, and a file with no silence sounds to its end.
    monkeypatch.setattr(ffmpeg, "stderr", lambda *args: "Audio: mp3, 44100 Hz\nsilence_start: 15.629\n")
    assert ends(Path("a.mp3")) == 15.629
    monkeypatch.setattr(ffmpeg, "stderr", lambda *args: "Audio: mp3, 44100 Hz\n")
    assert ends(Path("a.mp3")) == 15.752


def test_sound_start_is_the_end_of_the_silence_a_file_opens_on_and_zero_without_one(monkeypatch):
    """The numbers of a real take, which opens on 0.176 s of silence and pauses once inside its speech."""
    opening = "[silencedetect @ 0x1] silence_start: 0\n[silencedetect @ 0x1] silence_end: 0.176304 | d: 0.176304\n"
    pause = "[silencedetect @ 0x1] silence_start: 0.83\n[silencedetect @ 0x1] silence_end: 0.918866 | d: 0.088866\n"
    stream = "  Stream #0:0: Audio: mp3 (mp3float), 44100 Hz, mono, fltp, 128 kb/s\n"

    def starts(detected: str) -> float:
        monkeypatch.setattr(ffmpeg, "stderr", lambda *args: stream + detected)
        return audio.sound_start(Path("take.mp3"), noise_dbfs=NOISE_DBFS, min_run_seconds=MIN_RUN_SECONDS)

    monkeypatch.setattr(ffmpeg, "probe_duration", lambda path: 1.811)
    assert starts(opening + pause) == 0.176
    # A pause inside the speech is not the opening, and a file with no silence opens on sound.
    assert starts(pause) == 0.0
    assert starts("") == 0.0
    # A file that is silence from its first sample to its last holds no sound to start anywhere.
    assert starts("[silencedetect @ 0x1] silence_start: 0\n") == 0.0
    assert starts("[silencedetect @ 0x1] silence_start: 0\n[silencedetect @ 0x1] silence_end: 1.76 | d: 1.76\n") == 0.0


@pytest.mark.media
def test_sound_start_finds_the_first_sound_of_a_take_that_opens_on_silence(tmp_path):
    """The join puts 0.15 s of silence before the tone, which is where the sound then starts, and none without it."""
    tone = write_tone_with_tail(tmp_path / "tone.mp3", tail=0.5)
    take = tmp_path / "take.mp3"
    audio.concat_audio([audio.Placement(tone, lead=0.15)], take, bitrate="128k", sample_rate=44100)
    levels = {"noise_dbfs": NOISE_DBFS, "min_run_seconds": MIN_RUN_SECONDS}
    assert audio.sound_start(take, **levels) == pytest.approx(0.15, abs=0.01)
    assert audio.sound_start(tone, **levels) == 0.0
    assert ends(take) == pytest.approx(1.15, abs=0.03)


@pytest.mark.media
def test_sound_end_finds_the_last_sound_whether_or_not_the_container_counts_the_encoder_padding(tmp_path):
    """The sound ends where the tone ends, whether or not the container length counts the encoder padding.

    Some ffmpeg builds, such as the static 7.0 build for Apple silicon, count the mp3 encoder padding in the
    container length, so the silence ends just over 0.05 s before the container end. Newer builds, and the
    static builds for Linux and Windows, write the padding into the header, so the two lengths match.
    """
    take = write_tone_with_tail(tmp_path / "take.mp3", tail=1.3)
    assert ends(take) == pytest.approx(1.0, abs=0.03)


@pytest.mark.media
def test_a_level_is_read_from_the_whole_window_asked_for(tmp_path):
    """The last 40 ms of the tone is tone. A seek ahead of an mp3 input opens on silence about that long."""
    take = write_tone_with_tail(tmp_path / "take.mp3", tail=1.0)
    assert audio.rms_db(take, 0.95, 0.04) > NOISE_DBFS
    assert audio.rms_db(take, 1.05, 0.1) == audio.RMS_SILENCE_DBFS


@pytest.mark.media
def test_a_span_of_samples_opens_on_the_sample_asked_for(tmp_path):
    """A span cut from inside the tone is tone from its first millisecond to its last."""
    rate = 48000
    take = write_tone_with_tail(tmp_path / "take.mp3", tail=1.0)
    samples = audio.pcm_span(take, 0.5, 0.2, sample_rate=rate)
    assert len(samples) == pytest.approx(0.2 * rate, abs=2)
    loud = [at for at, sample in enumerate(samples) if abs(sample) > 1000]
    assert loud[0] / rate < 0.002 and loud[-1] / rate > 0.198


@pytest.mark.media
def test_a_span_of_samples_is_read_at_the_rate_the_project_renders_at(tmp_path):
    """`pcm_span` takes its rate from `[audio] sample_rate`, so nothing below the mix defaults one."""
    take = write_tone_with_tail(tmp_path / "tone.mp3", tail=0.2)
    samples = audio.pcm_span(take, 0.0, 0.5, sample_rate=48000)
    assert len(samples) == pytest.approx(24000, abs=2000)
    assert max(abs(s) for s in samples) > 1000


@pytest.mark.media
def test_a_span_of_samples_from_a_file_ffmpeg_cannot_read_is_a_tool_error(tmp_path):
    """The decode goes through `ffmpeg.raw`, so a failure is refused rather than read as silence."""
    broken = tmp_path / "not-audio.mp3"
    broken.write_bytes(b"this is not an mp3")
    with pytest.raises(ToolError):
        audio.pcm_span(broken, 0.0, 0.5, sample_rate=48000)


LOUDNORM = """[Parsed_loudnorm_0 @ 0x1]
{{
	"input_i" : "{i}",
	"input_tp" : "{tp}",
	"input_lra" : "0.00",
	"input_thresh" : "-70.00",
	"output_i" : "{i}",
	"output_tp" : "{tp}",
	"output_lra" : "0.00",
	"output_thresh" : "-70.00",
	"normalization_type" : "dynamic",
	"target_offset" : "{offset}"
}}
[out#0/null @ 0x2] video:0KiB audio:1500KiB
"""
"""What ffmpeg 8.1 prints at the end of a loudnorm pass, with the numbers a test chooses."""


def test_a_loudness_measurement_reads_every_number_loudnorm_printed(monkeypatch):
    monkeypatch.setattr(ffmpeg, "stderr", lambda *args: LOUDNORM.format(i="-21.75", tp="-18.06", offset="0.01"))
    read = audio.measure_loudness(Path("mix.mov"), AudioConfig())
    assert (read.i, read.tp, read.lra, read.thresh, read.offset) == (-21.75, -18.06, 0.0, -70.0, 0.01)


def test_a_silent_file_measures_as_no_loudness_rather_than_as_zero_lufs(monkeypatch):
    """loudnorm spells silence as -inf, which a pattern for digits read as 0.0 LUFS, the loudest film there is."""
    monkeypatch.setattr(ffmpeg, "stderr", lambda *args: LOUDNORM.format(i="-inf", tp="-inf", offset="inf"))
    read = audio.measure_loudness(Path("mix.mov"), AudioConfig())
    assert read.i == read.tp == float("-inf")


def test_a_pass_that_printed_no_measurement_is_a_tool_error(monkeypatch):
    monkeypatch.setattr(ffmpeg, "stderr", lambda *args: "size=N/A time=00:00:02.00\n")
    with pytest.raises(ToolError, match="no measurement"):
        audio.measure_loudness(Path("mix.mov"), AudioConfig())


def test_a_level_becomes_the_factor_that_plays_it() -> None:
    assert audio.gain(0) == 1.0
    assert round(audio.gain(-6), 3) == 0.501
    assert round(audio.gain(20), 3) == 10.0


@pytest.mark.media
def test_a_take_decodes_to_a_mono_wav_of_its_own_length(tmp_path):
    """The aligner is sent a WAV whose every size field is true, which a WAV piped out of ffmpeg's own muxer is not."""
    take = write_tone_with_tail(tmp_path / "take.mp3", tail=0.5)
    with wave.open(io.BytesIO(audio.wav(take, sample_rate=16000)), "rb") as sound:
        assert (sound.getnchannels(), sound.getsampwidth(), sound.getframerate()) == (1, 2, 16000)
        assert sound.getnframes() / sound.getframerate() == pytest.approx(1.5, abs=0.06)


def write_silence(path: Path, seconds: float) -> Path:
    """A take a voice answered with silence, which measures a sound end of nothing at all."""
    ffmpeg.run("-f", "lavfi", "-i", f"anullsrc=r=44100:cl=mono:d={seconds}", "-c:a", "libmp3lame", str(path))
    return path


@pytest.mark.media
def test_takes_cut_at_every_edge_join_into_one_track_of_the_placed_length(tmp_path):
    """A silent take plays nothing, a take cut under one frame and one cut inside its last word play what they keep.

    The silent take measures a sound end of 0, which once asked afade for a fade of no samples, a filter
    ffmpeg refuses, so every join after that take was kept failed.
    """
    silent = write_silence(tmp_path / "silent.mp3", 1.0)
    assert ends(silent) == 0.0
    tone = write_tone_with_tail(tmp_path / "tone.mp3", tail=0.3)
    rate = 48000
    parts = [
        audio.Placement(silent, lead=0.5, play=ends(silent), tail=0.7),
        audio.Placement(tone, lead=0.2, play=1 / rate, tail=0.3),
        audio.Placement(tone, lead=0.0, play=0.5, tail=0.4),
    ]
    out = tmp_path / "narration.mp3"
    audio.concat_audio(parts, out, bitrate="128k", sample_rate=rate)
    placed = sum(part.lead + (part.play or 0.0) + part.tail for part in parts)
    assert ffmpeg.probe_duration(out) == pytest.approx(placed, abs=0.06)
    assert audio.rms_db(out, 0.0, 1.2) < NOISE_DBFS
    assert audio.rms_db(out, 2.1, 0.4) > NOISE_DBFS
    assert audio.rms_db(out, 2.65, 0.3) < NOISE_DBFS
