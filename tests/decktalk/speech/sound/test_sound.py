"""The sound boundary: the context the adapter is built from and what a request to it is."""

from __future__ import annotations

from decktalk.results import SoundKind
from decktalk.settings import Settings
from decktalk.speech import sound
from decktalk.speech.sound import SoundRequest
from decktalk.speech.sound.elevenlabs import sound_body, sound_endpoint
from support.speech import NoSecrets


def test_the_context_names_the_voice_s_own_host_and_the_score_s_timeout() -> None:
    """The voice and the sound are bought on one account, so one machine-scoped key names the host of both."""
    settings = Settings()
    built = sound.context(settings, NoSecrets(), retries=3)
    assert built.base_url == str(settings.elevenlabs.base_url).rstrip("/")
    assert built.timeout_seconds == settings.score.timeout_seconds
    assert built.retries == 3


def test_a_stage_reads_the_endpoint_and_the_body_the_adapter_publishes() -> None:
    """A ledger digest is taken over both, so the boundary answers exactly what the adapter sends."""
    request = SoundRequest(kind=SoundKind.EFFECT, prompt="a bright chime", seconds=2.0, model="m")
    assert sound.request_body(request) == sound_body(request)
    assert sound.endpoint(SoundKind.MUSIC) == sound_endpoint(SoundKind.MUSIC)
