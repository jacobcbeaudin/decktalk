"""The sound boundary, which is anything that writes an effect or a piece of music from a prompt.

DeckTalk buys sound from one service, whose adapter is the module beside this one, and this module
is everything a stage says to it: `provider` builds it, `endpoint` and `request_body` say what a
request to it is, and `PROVIDER` is the name its price is reported under. No stage spells the
vendor, so a change of service is a change to this package alone.

The adapter is built from a `SoundContext`, which carries values and never a project. `context`
reads those values from the settings: the service's own `base_url`, which the machine alone sets,
and the score's timeout.

The score asks for every sound as a `SoundRequest`, in DeckTalk's own words: its kind, its prompt,
how many seconds, the model, and for music which part of how many. The adapter renders a request
into the body its service reads. That body, with the endpoint the service publishes, is what a
sound's ledger digest is taken over, so a project that moves to another host of the same service
buys nothing again.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from ...results import SoundKind
from ...settings import Settings
from .. import Secrets

PROVIDER = "elevenlabs"
"""The name of the one service a sound is bought from, which a price names as who is paid for it."""


@dataclass(frozen=True)
class SoundContext:
    """Everything a sound provider needs from a project, with no project in it."""

    secrets: Secrets
    base_url: str  # its own table's base_url, such as [elevenlabs] base_url, which the machine alone sets
    timeout_seconds: int  # [score] timeout_seconds
    retries: int = 0
    """How many more times a busy or failed request is sent, which the machine alone decides."""


@dataclass(frozen=True)
class SoundRequest:
    """One sound a score item asks for, in DeckTalk's words and no vendor's.

    `seconds` is how much audio is asked for, which is what the request is priced by. `loop` asks
    for audio that meets its own end, which an ambience bed plays as. `influence` is how closely an
    effect or a bed follows its prompt, and `instrumental` keeps music free of vocals. Music longer
    than one answer is asked for in `parts` equal parts, and `part` counts from one.
    """

    kind: SoundKind
    prompt: str
    seconds: float
    model: str
    loop: bool = False
    influence: float | None = None
    instrumental: bool = False
    part: int = 1
    parts: int = 1


class SoundProvider(Protocol):
    """Writes one effect or one piece of music from the request a score item describes."""

    name: str

    def effect(self, request: SoundRequest, *, output_format: str) -> bytes:
        """One sound effect or ambience bed, as the audio bytes."""
        ...

    def music(self, request: SoundRequest, *, output_format: str) -> bytes:
        """One piece of music, or one part of a longer one, as the audio bytes."""
        ...


def context(settings: Settings, secrets: Secrets, *, retries: int) -> SoundContext:
    """What the sound service is built from for one project: its base, the score's timeout and the project's secrets.

    The voice and the sound are bought on one account, so the base is the one the voice's table names.
    """
    base_url = str(settings.elevenlabs.base_url).rstrip("/")
    return SoundContext(
        secrets=secrets, base_url=base_url, timeout_seconds=settings.score.timeout_seconds, retries=retries
    )


def provider(context: SoundContext) -> SoundProvider:
    """The sound service, built for this context."""
    from .elevenlabs import ElevenLabsSound  # noqa: PLC0415  (a provider is built only when one is asked for)

    return ElevenLabsSound.for_context(context)


def endpoint(kind: SoundKind) -> str:
    """The endpoint this kind of sound is bought from as the service publishes it, which a ledger digest names."""
    from .elevenlabs import sound_endpoint  # noqa: PLC0415  (the adapter is imported only when it is asked about)

    return sound_endpoint(kind)


def request_body(request: SoundRequest) -> Mapping[str, Any]:
    """The body `request` is sent as, which a ledger digest is taken over."""
    from .elevenlabs import sound_body  # noqa: PLC0415  (the adapter is imported only when it is asked about)

    return sound_body(request)


__all__ = ["SoundContext", "SoundProvider", "SoundRequest", "request_body"]
