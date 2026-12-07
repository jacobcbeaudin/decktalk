"""The one table: a command is its function's signature, and everything else is read off that.

A command's row is the function itself. Its parameters are its own flags, its return annotation is the result model it
answers with, and the flags it shares with other commands are derived from that annotation, so there
is no side table to drift from the functions it describes.

One parser feeds three renderings, which are `--help`, the generated reference page
and `decktalk schema`. A command never prints: it returns its result and the session renders it, so
the table, the JSON object and the exit code are one decision made in one place.

Nothing under `cli/` imports a stage at module level, which is what keeps `decktalk schema` and a
refused `--set` as cheap as reading a signature.
"""

from __future__ import annotations

import difflib
import functools
import inspect
import itertools
import re
import signal
import sys
import textwrap
import threading
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any, cast

import typer

# Typer carries its own copy of Click and publishes no name for the classes a subclass of its commands
# is handed or for the refusals its parser raises. Click's own classes are different classes, so an
# `except` or an annotation written against them would miss every object Typer makes. This module is
# the one place that reaches into the copy, and `catalog.py` takes the two it needs from here. A
# command function names its context as `typer.Context`, which is the name Typer publishes for it.
from typer._click import Context, HelpFormatter, Parameter
from typer._click.core import Command
from typer._click.exceptions import ClickException, NoSuchOption, UsageError
from typer._click.parser import _OptionParser, _ParsingState
from typer.core import TyperCommand, TyperGroup, TyperOption
from typer.main import get_command

from decktalk import __version__
from decktalk.cli.options import (
    DOCS,
    GLOBALS,
    PROMPT_FLAGS,
    SHARED,
    SHARED_LINE,
    FailOn,
    Group,
    Panel,
    restated,
    shared_for,
)
from decktalk.cli.session import Globals, Session
from decktalk.errors import Cancelled, DeckTalkError, ErrorCode, ErrorInfo, Exit
from decktalk.findings import Code, Threshold
from decktalk.results import Result

PROGRAM = "decktalk"
"""The name every usage line and every hint spells, whatever the file the entry point is in."""


def docs_for(*path: str) -> str:
    """Where the reference page explains one command, built from the command rather than spelled.

    The generated page gives every command a heading of its whole command line, and the site turns
    a heading into an anchor by lowercasing it and making each run of punctuation one hyphen. A link
    written by hand beside the command drifts the moment either side is renamed, so it is derived
    here from the same words the parser already carries.
    """
    return f"{DOCS}#{'-'.join((PROGRAM, *path))}"


PURPOSE = (
    "Every picture lands on its word. DeckTalk turns a markdown script, HTML slides and your voice "
    "into one narrated mp4."
)

SUMMARY_MARGIN = 6
"""Calibration: how much narrower than the help a command's one-line summary is cut, which leaves the indent and
the gap before the summary on the same line."""

EPILOG_WIDTH = 78
"""Truth: how wide a command's closing paragraph is wrapped, which is the width the tree's own footer is written at."""

EPILOG = "\n".join(
    (
        textwrap.fill(
            "Every command prints one JSON object with --json, carrying its own fields beside schema, ok, run, "
            "findings and error. Run decktalk schema for the whole contract in one call, and decktalk config "
            "explain KEY for a setting's sentence, range and default. Exit codes: "
            + ", ".join(f"{code.value} {code.phrase}" for code in Exit)
            + ".",
            width=EPILOG_WIDTH,
            break_on_hyphens=False,
        ),
        f"Docs: {DOCS}",
    )
)
"""The tree's own footer, whose exit codes are read from the one exit table."""

HELP_SENTENCE = "Print this help and exit."
"""What `-h` says, which is a sentence rather than Click's own line about showing a message."""

PANELS: tuple[str, ...] = tuple(panel.value for panel in Panel)
"""The order a command's own option panels are read in, which is the order a run meets them."""

_current: Session | None = None
"""This process's session, held so that a refusal made before a command ran still renders."""

_order = itertools.count()
"""Where each command sits in the source, which is the order its group prints it in."""

CONTEXT = {"help_option_names": ["-h", "--help"], "show_default": False}
"""Settings every command shares. A default is written into its own sentence, never in brackets."""


class Quiet:
    """The help shared by the two formatters below, which is the one place a default is not bracketed.

    Every default that matters is written into the sentence that explains it, in the words a reader
    needs rather than in a bracket, so Click's own bracket is turned off once here rather than on
    every option.
    """

    def get_params(self, ctx: Context) -> list[Parameter]:
        """Every parameter, with the bracketed default turned off before anything renders one."""
        params: list[Parameter] = super().get_params(ctx)  # ty: ignore[unresolved-attribute]
        for param in params:
            if isinstance(param, TyperOption):
                param.show_default = False
        return params

    def get_help_option(self, ctx: Context) -> TyperOption | None:
        """The help option with our own sentence on it."""
        return _help_option(super().get_help_option(ctx))  # ty: ignore[unresolved-attribute]


class DeckTalkCommand(Quiet, TyperCommand):
    """One command, whose options are printed under the headings the command itself declared."""

    def format_options(self, ctx: Context, formatter: HelpFormatter) -> None:
        """Write the options in their panels, with the ones in no panel last."""
        rows: dict[str, list[tuple[str, str]]] = {}
        for param in self.get_params(ctx):
            record = param.get_help_record(ctx)
            if record is None:
                continue
            rows.setdefault(getattr(param, "rich_help_panel", None) or "Options", []).append(record)
        for name in (*PANELS, "Options"):
            if rows.get(name):
                with formatter.section(name):
                    formatter.write_dl(rows[name])

    def format_epilog(self, ctx: Context, formatter: HelpFormatter) -> None:  # noqa: ARG002  (Click's signature)
        """Write the epilog as it was written, because its lines are already the width they want."""
        _write_block(formatter, SHARED_LINE, indent=True)
        if self.epilog:
            _write_block(formatter, self.epilog, indent=False)


NEGATIVE_NUMBER = re.compile(r"-\.?\d.*")
"""A word that opens with a minus sign and a digit, which is a value, because no flag opens with a digit."""


class TakesNegativeNumbers(DeckTalkCommand):
    """A command whose VALUE may be a negative number, such as the -25 of `narration.sound_end_noise_dbfs`.

    Click reads every word that opens with a dash as a flag, and a key whose every legal value is
    negative could then never be set from the command line. A word that reads as a negative number is
    handed on as an argument, and every other word that opens with a dash is still a flag.
    """

    def make_parser(self, ctx: Context) -> _OptionParser:
        """The command's parser, with a negative number kept as an argument in the place it was typed."""
        parser = super().make_parser(ctx)
        as_flag = parser._process_opts

        def as_value_or_flag(word: str, state: _ParsingState) -> None:
            if NEGATIVE_NUMBER.fullmatch(word):
                state.largs.append(word)
            else:
                as_flag(word, state)

        parser._process_opts = as_value_or_flag  # ty: ignore[invalid-assignment]
        return parser


class DeckTalkGroup(Quiet, TyperGroup):
    """The root command, whose subcommands are printed under the five headings of the tree."""

    def format_commands(self, ctx: Context, formatter: HelpFormatter) -> None:
        """Write the command tree grouped, which is how a reader learns what the tool is for.

        One name column is used across every group, so a reader's eye keeps one line down the page
        rather than a different one under each heading.
        """
        rows: dict[str, list[tuple[int, str, str]]] = {}
        for name in self.list_commands(ctx):
            command = self.get_command(ctx, name)
            if command is None or command.hidden:
                continue
            panel = getattr(command, "rich_help_panel", None) or "Commands"
            rows.setdefault(panel, []).append(
                (written(command), name, command.get_short_help_str(formatter.width - SUMMARY_MARGIN))
            )
        column = max((len(name) for group in rows.values() for _, name, _ in group), default=0)
        for group in (*(member.value for member in Group), "Commands"):
            if rows.get(group):
                with formatter.section(group):
                    formatter.write_dl([(name.ljust(column), help) for _, name, help in sorted(rows[group])])

    def format_epilog(self, ctx: Context, formatter: HelpFormatter) -> None:  # noqa: ARG002  (Click's signature)
        """Write the footer as it was written, which is the contract a reader leaves the page with."""
        if self.epilog:
            _write_block(formatter, self.epilog, indent=False)


def written(command: Command) -> int:
    """Where one command was written, which is its own place or the first place inside a group."""
    inside = getattr(command, "commands", None)
    if inside:
        return min(written(each) for each in inside.values())
    return int(getattr(command.callback, "order", 0))


def _help_option(option: TyperOption | None) -> TyperOption | None:
    """One help option with our sentence written onto it, whichever command asked for it."""
    if option is not None:
        option.help = HELP_SENTENCE
    return option


def _write_block(formatter: HelpFormatter, text: str, *, indent: bool) -> None:
    """Write a block of already-wrapped lines, which a rewrap would turn into a different paragraph."""
    formatter.write_paragraph()
    prefix = " " * 2 if indent else ""
    for line in text.splitlines():
        formatter.write(f"{prefix}{line}\n" if line else "\n")


app = typer.Typer(
    cls=DeckTalkGroup,
    name=PROGRAM,
    help=PURPOSE,
    epilog=EPILOG,
    add_completion=False,
    pretty_exceptions_enable=False,
    rich_markup_mode=None,
    invoke_without_command=True,
    context_settings=CONTEXT,
)
"""The parser, the help and the dispatch, all of which are read from the command functions below."""


def command[F: Callable[..., object]](
    name: str | None = None,
    *,
    group: Group,
    to: typer.Typer | None = None,
    epilog: str = "",
    short_help: str = "",
    helps: Mapping[str, str] | None = None,
    cls: type[DeckTalkCommand] = DeckTalkCommand,
) -> Callable[[F], F]:
    """Register one command, whose parameters are its own and whose shared flags are derived.

    `eval_str` is load bearing: the modules are written under postponed annotations, so the return
    annotation is the string `"BuildResult"` until it is evaluated, and the shared flags are chosen
    from the model it names. `epilog` is the command's own lead sentence, which the closing
    paragraph follows with the fields of that model and the command's docs link. `helps` gives a
    flag this command's own sentence, because a flag that means something narrower here has to say
    so on the one help screen a reader of this command sees. `cls` is the command's class, for the
    one command that parses its line differently.
    """

    def register(fn: F) -> F:
        signature = inspect.signature(fn, eval_str=True)
        result = signature.return_annotation
        parameters = _reworded([*signature.parameters.values(), *shared_for(result)], helps or {})
        wrapper = _client(fn, name or str(getattr(fn, "__name__", "")))
        wrapper.__signature__ = signature.replace(  # ty: ignore[unresolved-attribute]
            parameters=parameters, return_annotation=inspect.Signature.empty
        )
        wrapper.__annotations__ = {param.name: param.annotation for param in parameters}
        wrapper.result = result  # ty: ignore[unresolved-attribute]
        wrapper.order = next(_order)  # ty: ignore[unresolved-attribute]
        called = name or str(getattr(fn, "__name__", ""))
        path = (str(to.info.name), called) if to is not None else (called,)
        (to or app).command(
            called,
            cls=cls,
            rich_help_panel=group.value,
            epilog=_epilog(epilog, result, path),
            short_help=short_help or None,
        )(wrapper)
        return fn

    return register


def _epilog(lead: str, result: object, path: tuple[str, ...]) -> str:
    """A command's closing paragraph: its lead, the fields its JSON object carries, and its docs link.

    The fields are read off the result model, beside the envelope every result shares, because a
    list written by hand beside the command drifts the moment the model gains a field.
    """
    fields = result.model_fields if isinstance(result, type) and issubclass(result, Result) else {}
    own = [field.alias or name for name, field in fields.items() if name not in Result.model_fields]
    listed = f"{', '.join(own[:-1])} and {own[-1]}" if len(own) > 1 else "".join(own)
    carried = f"The JSON object carries {listed}." if own else ""
    said = textwrap.fill(" ".join(filter(None, (lead, carried))), width=EPILOG_WIDTH, break_on_hyphens=False)
    return "\n".join(filter(None, (said, f"Docs: {docs_for(*path)}")))


def _reworded(parameters: list[inspect.Parameter], helps: Mapping[str, str]) -> list[inspect.Parameter]:
    """The parameters with this command's own sentences on them, refusing a sentence for a flag it lacks."""
    stray = sorted(set(helps) - {param.name for param in parameters})
    if stray:
        raise TypeError(f"help was reworded for {', '.join(stray)}, which this command does not take")
    return [
        param.replace(annotation=restated(param.annotation, help=helps[param.name])) if param.name in helps else param
        for param in parameters
    ]


def _client(fn: Callable[..., object], name: str) -> Callable[..., int]:
    """Wrap one command so that it takes its own parameters alone and answers with an exit code.

    The shared flags are taken off the call here, which is what lets a command read none of them and
    lets `decktalk --json build` and `decktalk build --json` mean the same thing.
    """

    @functools.wraps(fn)
    def wrapper(**arguments: object) -> int:
        context = cast("Context", arguments.pop("ctx"))
        shared = {key: arguments.pop(key) for key in list(arguments) if key in SHARED}
        session = _begin(context, shared, command=name)
        if shared.get("yes"):
            raise _yes_refused(context)
        answered = fn(ctx=context, **arguments)
        if isinstance(answered, Result):
            return session.report(answered)
        return session.document(answered)

    return wrapper


def _begin(context: Context, shared: dict[str, object], *, command: str) -> Session:
    """This command's session, which is the root's flags with the ones after the command name on top."""
    global _current  # one process runs one command, and a refusal must still render
    base = context.find_root().obj
    flags = base.flags if isinstance(base, Session) else Globals()
    merged = flags.merged({key: value for key, value in shared.items() if key in _GLOBAL_NAMES})
    fail_on = cast("FailOn", shared.get("fail_on") or FailOn.ERROR)
    session = Session(
        merged,
        command=command,
        threshold=Threshold(
            stop_on=fail_on.stops_on, allow=frozenset(cast("Sequence[Code] | None", shared.get("allow")) or ())
        ),
        spend=cast("bool | None", shared.get("spend")),
        max_cost=cast("float | None", shared.get("max_cost")),
    )
    context.obj = session
    _current = session
    return session


_GLOBAL_NAMES = frozenset(name for name, _, _ in GLOBALS)
"""The shared names that are globals rather than families, which are the ones a command may restate."""


def _yes_refused(context: Context) -> UsageError:
    """The refusal `--yes` earns, which names this command's own prompt flags rather than a topic.

    One token that authorises buying, an overwrite and a lost take is how an agent spends money it
    was told to ask about, so the flag is recognised and refused rather than left unknown.
    """
    named = sorted(
        flag
        for param in context.command.get_params(context)
        for flag in (*param.opts, *param.secondary_opts)
        if flag in PROMPT_FLAGS
    )
    answers = ", ".join(named) if named else "no flag, because this command asks nothing"
    return UsageError(f"--yes answers nothing. The prompts of this command are answered by {answers}.", ctx=context)


def _version(value: bool) -> None:
    """Print the version and exit, which is eager so that no project is read to answer it."""
    if not value:
        return
    typer.echo(__version__)
    raise typer.Exit(0)


def root(
    ctx: Context,
    version: Annotated[  # noqa: ARG001  (the eager callback reads it and exits before the body runs)
        bool,
        typer.Option("--version", callback=_version, is_eager=True, help="Print the version and exit."),
    ] = False,
    **flags: object,
) -> int:
    """Every picture lands on its word. DeckTalk turns a markdown script, HTML slides and your voice
    into one narrated mp4."""
    global _current  # one process runs one command, and a refusal must still render
    session = Session(Globals(**cast("dict[str, Any]", flags)), command="")
    ctx.obj = session
    _current = session
    if ctx.invoked_subcommand is None:
        # The help is written as Click formatted it, because a renderer that rewrapped it would
        # print a different page from the one `--help` prints.
        session.err.file.write(ctx.get_help() + "\n")
        session.err.file.write(f"\nProject: {(session.flags.project or Path.cwd()).as_posix()}\n")
        raise typer.Exit(0)
    return 0


def _rooted(fn: Callable[..., int]) -> Callable[..., int]:
    """The root callback with the globals put in place of its `**flags`, shown on the root's own help.

    They are read from the one declaration every command takes them from, and `--yes` stays off the
    root because the root asks nothing for it to refuse.
    """
    signature = inspect.signature(fn, eval_str=True)
    ctx, version = signature.parameters["ctx"], signature.parameters["version"]
    flags = [
        inspect.Parameter(
            name, inspect.Parameter.KEYWORD_ONLY, annotation=restated(annotation, hidden=False), default=default
        )
        for name, annotation, default in GLOBALS
    ]
    fn.__signature__ = signature.replace(  # ty: ignore[unresolved-attribute]
        parameters=[ctx, *flags, version.replace(kind=inspect.Parameter.KEYWORD_ONLY)]
    )
    return fn


app.callback()(_rooted(root))


STOP_SIGNALS = tuple(getattr(signal, name) for name in ("SIGTERM", "SIGHUP") if hasattr(signal, name))
"""The signals a host, a CI job or a closed terminal stops a command with, where the platform has them."""


@contextmanager
def stops_as_an_interrupt() -> Generator[None]:
    """Have each stop signal raise what a Ctrl-C raises, for as long as one command runs.

    Python ends on either signal without running a `finally`, so a build a host stopped would leave
    its events file open and its ffmpeg encoding. Raised as an interrupt, the stop takes the path
    every stage already cleans up on. Only the main thread may set a handler, so a caller that runs
    `main` on another thread keeps the handlers it has.
    """
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def stop(_number: int, _frame: object) -> None:
        raise KeyboardInterrupt

    before = {number: signal.signal(number, stop) for number in STOP_SIGNALS}
    try:
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def main(argv: Sequence[str] | None = None) -> int:
    """Run one command line and give back its exit code, with every refusal rendered as one block.

    `standalone_mode` is off because Typer would otherwise print its own panel and exit 2 with no
    object on stdout, which is the one thing `--json` promises never happens.
    """
    global _current  # one process runs one command, and a refusal must still render
    arguments = list(sys.argv[1:] if argv is None else argv)
    _current = Session(Globals(json_out="--json" in arguments), command="")
    parser = get_command(app)
    try:
        with stops_as_an_interrupt():
            answered = parser.main(args=arguments, prog_name=PROGRAM, standalone_mode=False)
    except (UsageError, ClickException) as refused:
        return _session().reported(_usage(refused))
    except (typer.Abort, KeyboardInterrupt):
        # silent: the interrupt is reported as the CANCELLED refusal below.
        return _session().failed(Cancelled("The caller stopped the run."))
    except DeckTalkError as refused:
        return _refused(_session(), refused)
    except Exception as failure:  # noqa: BLE001  (anything else is a bug, reported as one)
        return _session().bug(failure)
    return int(answered or 0)


def _refused(session: Session, refused: DeckTalkError) -> int:
    """Report a refusal, with the result of what the run made when it carries one.

    A run stopped or refused after it bought something carries that result, which under `--json` is
    the one object printed, its `error` the refusal. Otherwise the error block goes to stderr and the
    result is rendered as a finished one is, so the reader sees what the run spent.
    """
    made = refused.result
    if not isinstance(made, Result):
        return session.failed(refused)
    if not session.flags.json_out:
        session.failed(refused)
    return session.report(made)


SUGGESTION_CUTOFF = 0.75
"""Calibration: how alike an unknown flag and a real one must be before the refusal names the real one.

At this cutoff a one-letter slip of a real flag is named, and an unrelated word such as `--bogus`
is not taken for `--verbose`.
"""


def _unknown_option(refused: NoSuchOption, where: Context | None) -> str:
    """The refusal of a flag this command does not take, naming the one flag it most likely meant."""
    flags = sorted(
        flag
        for param in (where.command.get_params(where) if where is not None else ())
        for flag in (*param.opts, *param.secondary_opts)
        if flag.startswith("--")
    )
    close = difflib.get_close_matches(refused.option_name, flags, n=1, cutoff=SUGGESTION_CUTOFF)
    meant = f" Did you mean {close[0]}?" if close else ""
    return f"{refused.option_name} is not a flag of this command.{meant}"


def _session() -> Session:
    """The session a refusal renders through, which is this run's own or a bare one."""
    return _current if _current is not None else Session(Globals(), command="")


def _usage(refused: ClickException) -> ErrorInfo:
    """A refused command line as one error object, naming the command that was being parsed.

    No usage block is printed above it, because the block repeats what `--help` says better and the
    reader needs the sentence saying what was wrong with what they wrote.
    """
    where = getattr(refused, "ctx", None)
    path = where.command_path if where is not None else PROGRAM
    said = _unknown_option(refused, where) if isinstance(refused, NoSuchOption) else refused.format_message()
    return ErrorInfo(
        code=ErrorCode.USAGE,
        message=f"{path}: {said}",
        hint=f"Run {path} --help for this command's flags, or decktalk schema for the whole contract.",
        docs=ErrorCode.USAGE.url,
    )


__all__ = ["DOCS", "PROGRAM", "app", "command", "main"]
