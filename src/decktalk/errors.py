"""The refusals DeckTalk makes on purpose: nine codes, seven classes and the exit code each one takes.

An error means DeckTalk could not run or did not finish, so something is broken. A finding is
the other thing entirely, which is a judgement DeckTalk made about the project. Keeping the two
apart is why `except DeckTalkError` is worth writing: it catches an environment DeckTalk cannot work
in and never catches a bug in DeckTalk itself.

The count of classes is the count of distinct recoveries and not the count of codes. `USAGE` and
`INTERNAL` are codes with no class, because no library call produces either: a command line the
parser refused is the CLI's own refusal, and anything DeckTalk did not mean to raise reaches the
caller as it is and is reported as a bug. `DeckTalkError` is therefore the base class alone and is
never raised bare.

Each code carries the exit code its refusal takes, so the mapping is total by construction rather
than a table beside the list that a new code can miss.
"""

from __future__ import annotations

import signal
import threading
from enum import Enum, IntEnum
from typing import Any, ClassVar

from pydantic import Field, model_validator

from decktalk.findings import DOCS, Location, Model
from decktalk.secret import redact, redacted

SIGNALLED_BASE = 128
"""Truth: a shell reports a process a signal stopped as this plus the signal's number."""

BROKEN_CODE = 3
"""Truth: the first code past the three a finished or refused run takes, which every other failure shares."""


class Exit(IntEnum):
    """Every code a run can exit with, with the sentence that says what it means and the phrase help prints.

    It is the one exit table: the error codes take theirs from it, a judged run takes the first two,
    and `decktalk schema` and the help epilog are both written from it. 130 is the shell's own code
    for a signalled process.
    """

    sentence: str
    phrase: str

    def __new__(cls, code: int, sentence: str, phrase: str) -> Exit:
        member = int.__new__(cls, code)
        member._value_ = code
        member.sentence = sentence
        member.phrase = phrase
        return member

    FOUND_NOTHING = (
        0,
        "The command ran and found nothing at or above the threshold --fail-on set.",
        "found nothing at the --fail-on threshold",
    )
    FOUND_SOMETHING = (
        1,
        "The command ran and found something at or above the threshold --fail-on set.",
        "found something at it",
    )
    REFUSED = 2, "The command line was refused, which is USAGE or APPROVAL.", "refused the command line"
    BROKEN = BROKEN_CODE, "The command could not run, which is every other error code.", "could not run"
    INTERRUPTED = SIGNALLED_BASE + signal.SIGINT, "The caller stopped the run.", "interrupted"


class ErrorCode(Enum):
    """Why DeckTalk could not run, with the sentence a reader meets and the exit code it takes.

    The value is the code as JSON writes it and as the docs URL spells it. Each is a noun naming
    what is missing or wrong, never an imperative naming what the tool wishes the caller would do.
    """

    sentence: str
    remedy: str
    """What to do about the refusal, which the code's docs page says under What to do."""
    exit_code: Exit

    def __new__(cls, code: str, exit_code: Exit, sentence: str, remedy: str) -> ErrorCode:
        member = object.__new__(cls)
        member._value_ = code
        member.exit_code = exit_code
        member.sentence = sentence
        member.remedy = remedy
        return member

    def __repr__(self) -> str:
        return f"{type(self).__name__}.{self.name}"

    @property
    def url(self) -> str:
        """This code's row on the docs page of error codes, which every printed error block carries."""
        return f"{DOCS}/errors#{self.name}"

    INPUT = (
        "INPUT",
        Exit.BROKEN,
        "An input is missing, unreadable or malformed.",
        "Correct the file, the key or the argument the message names, then run the command again. The hint says "
        "where to look. A key that belongs to the machine is moved with the `decktalk config set` line the hint "
        "names, and a program this machine does not allow is allowed with `record.programs`.",
    )
    NOT_BUILT = (
        "NOT_BUILT",
        Exit.BROKEN,
        "A file a stage needs was never built.",
        "Run the command the hint names, or `decktalk build`, which runs every stage in order. `decktalk status` "
        "names the next command to run.",
    )
    PROVIDER = (
        "PROVIDER",
        Exit.BROKEN,
        "A provider could not be reached, refused the request, or failed it.",
        "Read the HTTP status in the message: a 401 is a key the provider does not accept, and a 429 or a 5xx usually "
        "passes on a later run. Follow the hint before you run the command again. A plain `decktalk narrate` buys "
        "only the turns not on disk, a run that replaces takes would buy again the ones it already replaced, and a "
        "request that was possibly charged is checked against the account's usage first.",
    )
    TOOL = (
        "TOOL",
        Exit.BROKEN,
        "A tool DeckTalk runs is missing or failed: ffmpeg, Chromium, a page that stopped answering or ran past its "
        "deadline, a program the project names, a fix install runs, the preview server's address, or the mix of a "
        "strict assemble that missed its loudness.",
        "Run `decktalk doctor` to see what is missing and `decktalk install` to fetch it. A page that stopped "
        "answering or ran past its deadline is found with `decktalk serve`, and `record.page_deadline_seconds` gives "
        "a slow machine longer. A tool that is installed and failed is cleared by what the hint names, which for a "
        "strict assemble is the loudness keys of `[audio]`.",
    )
    LOCKED = (
        "LOCKED",
        Exit.BROKEN,
        "Another writer holds this project's build directory.",
        "Let the run the message names finish, or stop it. The lock belongs to that process, so deleting a file is "
        "never needed.",
    )
    APPROVAL = (
        "APPROVAL",
        Exit.REFUSED,
        "A step was not approved, by a flag or by a person at a terminal: a spend, a spend --max-cost refuses or "
        "cannot price, an init into a directory that holds files, a password install asks for, or an untrusted page "
        "in a run that may spend.",
        "Pass `--spend` to approve a spend, with `--max-cost N` beside it to refuse a run whose most is over N US "
        "dollars, or `--no-spend` to buy nothing. For any other step, follow the hint, which names the command that "
        "approves it.",
    )
    CANCELLED = (
        "CANCELLED",
        Exit.INTERRUPTED,
        "The caller stopped the run.",
        "Run the command again when you mean to. Every turn voiced before the stop is on disk, so a plain "
        "`decktalk narrate` does not buy it again. A stopped run that was replacing takes would buy them again, so "
        "run the command its hint names instead.",
    )
    USAGE = (
        "USAGE",
        Exit.REFUSED,
        "The command line was refused, and a retry as written fails again.",
        "Correct the line with `decktalk COMMAND --help`. `decktalk schema` prints every command and flag as one JSON "
        "object.",
    )
    INTERNAL = (
        "INTERNAL",
        Exit.BROKEN,
        "A bug in DeckTalk, with a traceback under -v.",
        "Run the command again with `-v`, which prints the traceback, and report it as a bug with the command line "
        "that raised it.",
    )


class DeckTalkError(Exception):
    """The base of every refusal DeckTalk makes on purpose, which is never raised by itself.

    A raiser carries the smallest next action as `hint`, which is a whole command with its flags
    rather than a topic, and the place the reader should open as `location`.

    A `narrate` stopped once its takes are under way, and a `score` or `build` stopped after it paid
    for something, carry the result their command answers with as `result`, with this refusal as its
    `error`, so what the run spent is reported even though the run did not finish. It is None on
    every other refusal. It is typed as an object because the results are built on these errors.
    """

    code: ClassVar[ErrorCode]

    def __init__(self, message: str, *, hint: str | None = None, location: Location | None = None) -> None:
        # A message quotes what a tool or a service said, so every registered secret is taken out of it
        # before the exception exists, and `str()` of it, its hint and its error object hold none.
        super().__init__(redact(message))
        self.hint = redact(hint) if hint is not None else None
        self.location = location
        self.result: object | None = None


class InputError(DeckTalkError):
    """An input is missing, unreadable or inconsistent.

    The input is a file the author writes, the machine file, a setting or an argument.
    """

    code = ErrorCode.INPUT


class NotBuiltError(DeckTalkError):
    """A stage needs an artifact that no earlier run produced, and the hint names the command that makes it."""

    code = ErrorCode.NOT_BUILT


class ProviderError(DeckTalkError):
    """A provider could not be reached, refused the request, or failed it."""

    code = ErrorCode.PROVIDER

    def __init__(
        self,
        message: str,
        *,
        hint: str | None = None,
        location: Location | None = None,
        retryable: bool = False,
        reached: bool = True,
        possibly_charged: bool = False,
        status: int | None = None,
    ) -> None:
        super().__init__(message, hint=hint, location=location)
        self.status = status
        """The HTTP status the provider answered with, or None when no status came back."""
        self.retryable = retryable
        """True when the same request may succeed later, which is what decides whether a caller waits."""
        self.reached = reached
        """False when nothing answered at all, so the request was never received and nothing was billed."""
        self.possibly_charged = possibly_charged
        """True when a provider that bills may have billed the request, because its reply broke after it was sent."""


class ToolError(DeckTalkError):
    """A tool DeckTalk runs is unavailable or failed a call, which `ErrorCode.TOOL` lists in full."""

    code = ErrorCode.TOOL


class ProjectLocked(DeckTalkError):
    """Another writer holds this project's build directory, so this run would overwrite its work."""

    code = ErrorCode.LOCKED


class ApprovalRequired(DeckTalkError):
    """A step was not approved, by a flag or by a person at a terminal, which `ErrorCode.APPROVAL` lists in full.

    This is a library class and not a command-line concept, because a future service refuses the
    same spend for the same reason and must carry the same price with its refusal.
    """

    code = ErrorCode.APPROVAL


class Cancelled(DeckTalkError):
    """The run stopped before a section started, because its caller cancelled or interrupted it or its pool halted."""

    code = ErrorCode.CANCELLED


class Cancel:
    """The token a caller holds to stop a run, which every mutating call takes and checks.

    It is thread safe, because the caller that stops a run holds it on a thread of its own, such as
    a service's request handler, and never on the thread doing the work. A stage checks it between
    sections, and a pool of workers starts no section once it is set, so a cancelled run leaves whole
    artifacts behind rather than half of one. A terminal's Ctrl-C does not set it: the interrupt
    reaches the run's own thread as `KeyboardInterrupt`, which `decktalk.stages.pool` answers the
    same way.
    """

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        """Ask the run to stop at its next section boundary."""
        self._event.set()

    def is_set(self) -> bool:
        """True once the caller has asked the run to stop."""
        return self._event.is_set()

    def check(self) -> None:
        """Raise `Cancelled` when the caller has asked the run to stop, which is what a stage calls."""
        if self._event.is_set():
            raise Cancelled("The caller stopped this run.", hint="Run the command again to start a fresh run.")


class ErrorInfo(Model):
    """The `error` of a result: why the command could not run, and what would let it.

    It is filled when the command could not run, and on the result a stopped or refused run carries
    of what it bought. A reader that finds it null knows the command ran to its end and that every
    judgement is in `findings`.
    """

    code: ErrorCode = Field(description="The code a caller dispatches on, such as NOT_BUILT.")
    message: str = Field(description="One sentence saying what is wrong, with the measured detail in it.")
    hint: str | None = Field(
        None,
        description=(
            "The smallest next action, or null. A refusal names the whole command that clears it, and a bug "
            "says how to report it."
        ),
    )
    location: Location | None = Field(None, description="The file and line to open, or null.")
    docs: str = Field(description="The docs page for this code.")

    @model_validator(mode="before")
    @classmethod
    def _redacted(cls, given: Any) -> Any:  # noqa: ANN401  (whatever the error is being built from)
        """Take every registered secret out of the error before it exists, whichever path built it."""
        return redacted(given)

    @classmethod
    def of(cls, error: DeckTalkError) -> ErrorInfo:
        """The error as a result carries it, which is the one place an exception becomes data."""
        return cls(
            code=error.code,
            message=str(error),
            hint=error.hint,
            location=error.location,
            docs=error.code.url,
        )

    @classmethod
    def of_failure(cls, failure: BaseException) -> ErrorInfo:
        """Whatever ended a run as a result carries it, which is how a run's last line says why it ended.

        A refusal keeps its own code. An interrupt is the caller stopping the run, as a cancel token
        is. Anything else is a bug in DeckTalk, and only its type and message are kept, because a
        traceback carries locals and paths that nothing has checked for a secret.
        """
        if isinstance(failure, DeckTalkError):
            return cls.of(failure)
        if isinstance(failure, KeyboardInterrupt):
            return cls(code=ErrorCode.CANCELLED, message="The run was interrupted.", docs=ErrorCode.CANCELLED.url)
        return cls(
            code=ErrorCode.INTERNAL,
            message=f"{type(failure).__name__}: {failure}",
            hint="Run the command again with -v for the traceback, and open an issue with it.",
            docs=ErrorCode.INTERNAL.url,
        )


def interrupted() -> Cancelled:
    """The refusal a Ctrl-C becomes inside `narrate`, `score` and `build`, which can carry what the run made.

    A bare `KeyboardInterrupt` has nowhere to hold a result, so those three raise this from it instead,
    and a caller meets an interrupt there exactly as it meets a cancel.
    """
    return Cancelled(
        "The run was interrupted.", hint="Run the command again, and everything this run already made is kept."
    )


HALTS = (DeckTalkError, KeyboardInterrupt, OSError)
"""What a stage that buys catches to carry what it bought: a refusal, a Ctrl-C, and a disk that refused a file."""


def as_refusal(failure: DeckTalkError | KeyboardInterrupt | OSError) -> DeckTalkError:
    """The refusal a run that stopped on `failure` raises.

    A refusal stays itself, a Ctrl-C becomes `interrupted()`, and an `OSError` is the machine refusing a
    file, a full disk or a permission, which is an input DeckTalk cannot work with rather than a bug in
    it, so it becomes an `InputError` naming the file.
    """
    if isinstance(failure, DeckTalkError):
        return failure
    if isinstance(failure, OSError):
        where = failure.filename if failure.filename is not None else "a file"
        reason = failure.strerror or str(failure) or type(failure).__name__
        return InputError(
            f"could not write {where}: {reason}.",
            hint="Free some space or fix the folder's permissions, then run the command again. "
            "What this run bought is kept.",
        )
    return interrupted()


STOPS = (Cancelled, KeyboardInterrupt)
"""What a caller raises to stop a run, which ends it as stopped rather than as failed."""


__all__ = [
    "ApprovalRequired",
    "Cancel",
    "Cancelled",
    "DeckTalkError",
    "ErrorCode",
    "ErrorInfo",
    "InputError",
    "NotBuiltError",
    "ProjectLocked",
    "ProviderError",
    "ToolError",
]
