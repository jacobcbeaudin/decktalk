"""What every call returns: one frozen result per command, each a flat object a reader can dispatch on.

`Result` reserves four keys and every result carries them. `schema` is the shape version, `ok` is
true when the command ran and judged nothing its threshold fails on, `findings` holds every
judgement and `error` is filled when the command could not run, or on the result a run stopped or
refused after it made something carries. A result whose command opens a run also declares `run`, and
one whose command writes files also declares `written`, so a reader learns from the schema which
commands do those things rather than meeting a null on the ones that do not.

A result also declares two facts about its own command rather than about its own JSON.
`reports_findings` says the command can report a judgement and `spends` says it can buy something,
and the command line derives `--fail-on`, `--allow`, `--spend/--no-spend` and `--max-cost` from them. They are
class facts rather than fields, so the shape a caller reads is unchanged and the command line needs
no list of its own beside the models.

Every result lives here rather than in the stage that fills it, because importing the command line
must load no stage, and because the row types a result carries would otherwise sit above it. Nothing
in this module imports a stage, a project or a machine.

Paths are stored project-relative the moment a stage fills them, so `model_dump_json()` with no
arguments is correct and a caller needs no root to read one. A field whose value changes between two
identical runs carries `volatile` in its schema, so a golden comparison drops it by declaration
rather than by a hand-written strip in every test.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from datetime import datetime
from decimal import ROUND_CEILING, ROUND_HALF_EVEN, Decimal
from enum import Enum
from typing import Annotated, ClassVar, Literal

from pydantic import AfterValidator, Field, JsonValue

from decktalk.errors import ErrorInfo
from decktalk.findings import Code, Finding, Model, ProjectPath
from decktalk.page import SECOND_DIGITS
from decktalk.pipeline import Outcome, Stage

SCHEMA = 1
"""The shape version every result carries, which a reader checks before it reads anything else.

It is also the folder the schemas are published in, `schemas/v1`, so the two are one number.
"""

VOLATILE: dict[str, JsonValue] = {"volatile": True}
"""What marks a field whose value differs between two otherwise identical runs."""

RunId = Annotated[
    str,
    Field(description="The id of the run this call opened, which names its events file.", json_schema_extra=VOLATILE),
]
"""The run id, declared once and carried by every result whose command opens a run."""

Written = Annotated[
    tuple[ProjectPath, ...],
    Field(default=(), description="Every file this run wrote, project-relative, in the order it wrote them."),
]
"""The files a run wrote, declared once and carried by every result whose command writes any."""

SETTINGS_FILE = (
    "decktalk.toml, project-relative, for a project write, or the machine file's absolute path for a machine "
    "write, because the machine file sits outside every project."
)
"""How a settings write names the file it wrote, which is the one result whose file may sit outside the project."""

SettingsWritten = Annotated[
    tuple[ProjectPath, ...],
    Field(default=(), description=f"The settings file this call wrote, or nothing when it wrote none: {SETTINGS_FILE}"),
]
"""The file a settings write wrote, which names the machine file whole because no project-relative path can."""

Elapsed = Annotated[
    float,
    Field(ge=0, description="How long this call took, in seconds.", json_schema_extra=VOLATILE),
    AfterValidator(lambda seconds: round(seconds, SECOND_DIGITS)),
]
"""A wall-clock duration, which is measured rather than computed and so is never compared.

It is rounded where it is declared, so a run, a stage, a section and a result all read their
clocks the same way and no emitter rounds for itself.
"""

SPEND = (
    "True when the caller let this run buy what is missing, which spend=True and --spend do. A run that may "
    "not buys nothing: a free provider still makes each missing take once a voice is named, a take that must "
    "be bought plays as a placeholder, and a sound that must be bought plays silence."
)
"""What the `spend` field of a result that can buy says, written once for every result that carries it."""

NextCommand = Annotated[
    str | None,
    Field(default=None, description="The whole command to run next, or null when nothing is next."),
]
"""A reading of project state that goes stale, so only `StatusResult`, which a caller takes fresh, carries it."""

SectionNumber = Annotated[int, Field(ge=0, description="The section this row is about, as the author numbered it.")]
"""A section's number, which is how the author numbers sections in decktalk.toml, counting from zero or one."""

SectionKey = Annotated[str, Field(description="The section's key, which names its files under build/.")]
"""A section's key, which is the stable name its recording and its section video are filed under."""


def section_key(number: int) -> str:
    """The key of the section with this number, which is its number in two digits."""
    return f"{number:02d}"


class CostState(Enum):
    """Whether a cost is what a run would cost or what it did cost."""

    ESTIMATE = "estimate"
    CHARGED = "charged"


class BillingBasis(Enum):
    """How a provider bills what it makes, which its adapter declares and every price is worked out by.

    A provider DeckTalk does not ship declares nothing, so its bill is `undeclared`: its price is
    nothing anybody stated, and `--max-cost` refuses to guard it. A build's total that adds a bill per
    character to a bill per second is `mixed`, and carries the rate of each.
    """

    PER_CHARACTER = "per_character"
    PER_SECOND = "per_second"
    FREE = "free"
    UNDECLARED = "undeclared"
    MIXED = "mixed"


class Layer(Enum):
    """Which of the five layers set a settings value, lowest first.

    A key with no override is set by `default`, which is also what refuses `--max-cost` on a price
    nobody has stated: DeckTalk would be capping a spend against a number it made up.
    """

    DEFAULT = "default"
    MACHINE = "machine"
    PROJECT = "project"
    ENVIRONMENT = "environment"
    OVERRIDE = "override"


class Scope(Enum):
    """Which file a settings write lands in."""

    PROJECT = "project"
    MACHINE = "machine"


class Nature(Enum):
    """The four-way test every number takes, which decides whether it can be a key at all.

    A number is a key when a project could hold another value for a reason a sentence can state.
    Taste and apparatus are the two answers that make one, and truth and derived are the two that
    make a published number instead, so an agent that cannot find a setting learns the number is
    deliberately not one rather than proposing a setting that cannot exist. Calibration is the
    fifth answer and belongs to a published number alone: it is a fact measured once from a tool
    DeckTalk drives, so it is neither a standard nor arithmetic and no project may state it.
    """

    TASTE = "taste"
    APPARATUS = "apparatus"
    TRUTH = "truth"
    DERIVED = "derived"
    CALIBRATION = "calibration"


class Source(Enum):
    """Where the value in force is expected to come from, which decides who may write it.

    A stated key is one DeckTalk cannot know and the operator must supply, such as a price, which is
    why it names the evidence the operator reads it from.
    """

    CHOSEN = "chosen"
    STATED = "stated"


class ApiKeyState(Enum):
    """Whether the API key a provider's voiced run would use is in reach, which is asked and never revealed."""

    SET = "set"
    MISSING = "missing"


class KeySource(Enum):
    """Where a run would read an API key from, which is named and never the key itself."""

    ENVIRONMENT = "environment"
    DOTENV = "dotenv"


class TakeOutcome(Enum):
    """What one run did about one section's take."""

    VOICED = "voiced"
    KEPT = "kept"
    PLACEHOLDER = "placeholder"


class TakeState(Enum):
    """What the disk holds for one spoken section, judged against its current text, voice, model and voice settings."""

    VOICED = "voiced"  # a voiced take of the current inputs is held
    UNCHECKED = "unchecked"  # a voiced take of this text is held and no voice is named to match it
    STALE = "stale"  # the index's voiced take for this section, or for its text, is held under another digest
    PLACEHOLDER = "placeholder"  # only a placeholder of the current text is held
    MISSING = "missing"  # nothing this section could play is held


class SoundKind(Enum):
    """What one score item is, which decides where it sits in the mix."""

    MUSIC = "music"
    AMBIENCE = "ambience"
    EFFECT = "effect"


class SoundOutcome(Enum):
    """What one run did about one score item."""

    PLANNED = "planned"
    KEPT = "kept"
    GENERATED = "generated"


class SectionKind(Enum):
    """What a section plays, which is a recorded page or a video file the author supplied."""

    PAGE = "page"
    CLIP = "clip"


class Substitute(Enum):
    """What played in place of a section whose file was missing."""

    SLATE = "slate"
    BLACK = "black"


class SkipReason(Enum):
    """Why one measurement was not taken, so a skipped row is never read as a passing one."""

    AT_SECTION_START = "at_section_start"
    NO_CUES = "no_cues"
    NO_ONSET = "no_onset"
    NO_SLIDE = "no_slide"
    MOTION_LANDING = "motion_landing"
    RENDERED = "rendered"
    NOT_ASSEMBLED = "not_assembled"
    OPTED_OUT = "opted_out"
    TOO_CLOSE_TO_END = "too_close_to_end"


def counted(count: int, noun: str, plural: str | None = None) -> str:
    """A count and its noun, singular for one and plural otherwise, which every sentence that counts uses.

    The plural adds an s unless the caller names it, which a noun such as fix needs.
    """
    return f"{count:,} {noun if count == 1 else plural or noun + 's'}"


class _Priced(Model):
    """The fields every price carries, a stage's or a whole run's, and the sentence one stage's price is stated in."""

    state: CostState = Field(description="Whether this is what the run would cost or what it did cost.")
    sections: tuple[SectionNumber, ...] = Field(description="The sections this price covers, in script order.")
    characters: int = Field(ge=0, description="How many characters of script this price is for.")
    seconds: float = Field(
        ge=0, description="How many seconds of audio this price is for, which a per-second bill is priced on."
    )
    dollars: float = Field(ge=0, description="The price at the stated rate, in US dollars, rounded up to the cent.")
    ceiling_dollars: float = Field(
        ge=0,
        description=(
            "The most this run can cost, in US dollars, rounded up to the cent for each stage, so it never sits "
            "below what the run can pay and may sit up to a cent per stage above it."
        ),
    )
    billing: BillingBasis = Field(
        description="How the provider bills, which its adapter declares and the rate is per, or mixed for a run "
        "whose stages bill two ways."
    )
    dollars_per_1000_characters: float = Field(
        ge=0, description="The rate a per-character bill was worked out at, in US dollars per 1,000 characters."
    )
    dollars_per_minute: float = Field(
        ge=0, description="The rate a per-second bill was worked out at, in US dollars per minute of audio."
    )
    price_key: str | None = Field(
        description="The dotted key that states the rate, or null when the provider declares none to state."
    )
    averaged: bool = Field(
        description=(
            "True when the price is several rates together, such as music and effects bought at their own, so "
            "the rate is what they average to and `price_key` names the one least surely stated."
        ),
    )
    price_layer: Layer = Field(description="Which layer set that rate, where default means nobody stated it.")

    @property
    def buys(self) -> bool:
        """True when this price covers something to buy, which a run whose every take is on disk does not.

        A sound is priced on its seconds and covers no section and no character, so seconds count too.
        """
        return bool(self.sections) or self.characters > 0 or self.seconds > 0

    @property
    def free(self) -> bool:
        """True when the provider declares that it bills nothing, so the command line buys without asking.

        Free is what the adapter declares and never a rate of zero, because a zero rate on a provider
        that bills is somebody's statement about their plan, and a cap or a question still guards it.
        """
        return self.billing is BillingBasis.FREE

    @property
    def rate(self) -> str:
        """The rate this price was worked out at, in words, which every sentence that states a price ends on."""
        if self.billing is BillingBasis.PER_SECOND:
            stated = f"{rate_money(self.dollars_per_minute)} per minute of audio"
            return f"an average of {stated}" if self.averaged else stated
        if self.billing is BillingBasis.MIXED:
            return "the rates each stage states"
        return f"{money(self.dollars_per_1000_characters)} per 1,000 characters"

    @property
    def amount(self) -> str:
        """What the bill is counted in, which is seconds of audio for a per-second bill and characters otherwise."""
        # A sound shorter than a second still costs something, so it is never said to be none.
        audio = f"about {counted(max(round(self.seconds), 1) if self.seconds > 0 else 0, 'second')} of audio"
        if self.billing is BillingBasis.PER_SECOND or (self.seconds > 0 and self.characters == 0):
            return audio
        if self.billing is BillingBasis.MIXED:
            return f"{counted(self.characters, 'character')} and {audio}"
        return counted(self.characters, "character")

    @property
    def _made(self) -> str:
        """The verb a price that is not money says what the run does with, which is voicing speech and making sound."""
        charged = self.state is CostState.CHARGED
        if self.characters > 0:
            return "voiced" if charged else "voices"
        return "made" if charged else "makes"

    @property
    def _unstated(self) -> bool:
        """True when this price covers something a billing provider sells and nobody stated the rate it is priced at.

        Its figure is zero only because the default rate is, so saying the run buys nothing would be
        false at the moment a person is asked to approve it. A price that counts no character and no
        second still covers the sections of a buy that is not certain, such as a request that was
        sent and never answered.
        """
        billed = not self.free and self.billing is not BillingBasis.UNDECLARED
        return billed and self.buys and self.ceiling_dollars == 0 and self.price_layer is Layer.DEFAULT

    def _cannot_price(self, amount: str) -> str:
        """What a run does at a rate nobody stated, as the words that follow "This run", naming `amount` as bought."""
        key = f"{self.price_key} states no rate" if self.price_key else "no rate is stated for it"
        if self.characters > 0 or self.seconds > 0:
            return f"{self._made} {amount} on a provider that bills, and {key}, so DeckTalk cannot price it"
        if self.state is CostState.CHARGED:
            return (
                f"sent requests that were never answered to a provider that bills, and {key}, so DeckTalk cannot "
                "price what they may have cost"
            )
        return (
            "may buy again the takes on disk that could not be matched to a voice, on a provider that bills, and "
            f"{key}, so DeckTalk cannot price it"
        )

    @property
    def _unpriced(self) -> str:
        """The sentence for a price at a rate nobody stated, which says what is bought and never that nothing is."""
        if self.characters > 0 or self.seconds > 0 or self.state is CostState.CHARGED:
            return f"This run {self._cannot_price(self.amount)}."
        key = f"{self.price_key} states no rate" if self.price_key else "no rate is stated for it"
        return (
            "The takes on disk could not be matched to a voice, so this run may buy them again on a provider "
            f"that bills, and {key}, so DeckTalk cannot price it."
        )

    def _possibly(self, ceiling: float) -> str:
        """The clause for the requests a run sent that were never answered, naming the most the run may have spent."""
        return f"up to {money(ceiling)} if the provider billed the requests it never answered, at {self.rate}"

    @property
    def sentence(self) -> str:
        """This price in one sentence, which tells the figure a run certainly spends from its ceiling.

        A take that could not be matched to a voice may already be on disk, so it counts toward the
        ceiling and never toward the price. When the two differ the sentence says which is which,
        because "about $0.00, up to $0.14" reads as a contradiction to anyone not holding the rule.
        Every surface that states a price states this sentence, so the rule is written once.
        """
        rate = self.rate
        made = self._made
        if self.free and self.buys and self.ceiling_dollars == 0:
            return f"This run {made} {self.amount} for nothing, because the provider is free."
        if self.billing is BillingBasis.UNDECLARED and self.buys:
            return f"This run {made} {self.amount} on a provider that declares no bill, so DeckTalk cannot price it."
        if self._unstated:
            return self._unpriced
        counted_any = self.characters > 0 or self.seconds > 0
        if self.state is CostState.CHARGED:
            if self.dollars == self.ceiling_dollars == 0 and not counted_any:
                return "This run bought nothing."
            if self.ceiling_dollars > self.dollars:
                on = f" on {self.amount}" if self.dollars > 0 else ""
                return f"This run spent {money(self.dollars)}{on}, and {self._possibly(self.ceiling_dollars)}."
            return f"This run spent {money(self.dollars)} on {self.amount} at {rate}."
        if not self.buys:
            return "This run buys nothing."
        # A take nobody could match is a ceiling alone even at a stated rate of zero, because it may still be made.
        if self.dollars == self.ceiling_dollars and counted_any:
            return f"This run costs {money(self.dollars)} for {self.amount} at {rate}."
        if self.dollars == 0:
            return (
                "The takes on disk could not be matched to a voice, so this run costs up to "
                f"{money(self.ceiling_dollars)} at {rate}."
            )
        return (
            f"This run costs {money(self.dollars)} for the sections that certainly need a take, and up to "
            f"{money(self.ceiling_dollars)} if the takes that could not be matched to a voice need one too, "
            f"at {rate}."
        )


STAGE_OWNER = {Stage.NARRATE: "the narration's", Stage.SCORE: "the score's"}
"""How a sentence names what each stage that buys pays for, before the amount it pays for."""


class StageCost(_Priced):
    """What one stage that buys costs, at its own provider's bill, in its own state: charged when the stage had leave
    to buy."""

    provider: str = Field(
        description="The provider this row pays, which for the narration is one row per provider its voices name."
    )
    stage: Stage = Field(description="The stage this row is about.")

    @property
    def priced(self) -> bool:
        """True when this row is stated as money: its provider bills at a rate somebody stated, and it is not a
        ceiling alone."""
        billed = not self.free and self.billing is not BillingBasis.UNDECLARED
        return billed and not self._unstated and (self.dollars > 0 or self.ceiling_dollars == 0)

    def clause(self, *, named: bool = False) -> str:
        """This row as one clause of the whole run's sentence, which names the stage it prices.

        A row stated as money names its figure, what it pays for and its rate. A free row and a row
        nobody can price say what the run does for nothing or cannot price. A row that is a ceiling
        alone has no clause of its own, because the run's ceiling is said with `up_to`. `named` is
        given when another row of the same stage is in the price, so each says the provider it pays.
        """
        amount = f"{self.amount} on {self.provider}" if named else self.amount
        if self.priced:
            preposition = "on" if self.state is CostState.CHARGED else "for"
            return f"{money(self.dollars)} {preposition} {STAGE_OWNER[self.stage]} {amount} at {self.rate}"
        if self.free:
            return f"{self._made} {amount} for nothing, because the provider is free"
        if self.billing is BillingBasis.UNDECLARED:
            return f"{self._made} {amount} on a provider that declares no bill, so DeckTalk cannot price it"
        if self._unstated:
            return self._cannot_price(amount)
        return ""

    def up_to(self, ceiling: float) -> str:
        """The clause for what this row may cost beyond its figure, naming the whole run's `ceiling`.

        A price says that is a take that could not be matched to a voice, and a charge a request whose
        reply broke.
        """
        if self.state is CostState.CHARGED:
            return self._possibly(ceiling)
        return (
            f"up to {money(ceiling)} if the takes on disk that could not be matched to a voice need making again, "
            f"at {self.rate}"
        )


class Cost(_Priced):
    """What a run costs, priced once so a caller never works it out from a character count.

    `--max-cost` caps the whole run, and is compared against the `ceiling_dollars` of everything the
    run approved and never against `dollars`, because a provider charges one request at a time.
    """

    stages: tuple[StageCost, ...] = Field(
        description=(
            "One row per stage that buys, in pipeline order, each in its own state. A charged cost counts only "
            "its charged rows."
        )
    )

    @property
    def sentence(self) -> str:
        """This price in one sentence, naming each stage's figure and rate when more than one stage row buys.

        The rows said are the ones in this price's own state that buy. With one, or none, the price is
        said as one stage's would be. With more, every row stated as money is named with its figure,
        then each free row, each row nobody can price, and the run's ceiling when takes could not be
        matched to a voice, in pipeline order.
        """
        rows = [row for row in self.stages if row.state is self.state and row.buys]
        if len(rows) < 2:
            return super().sentence
        verb = "spent" if self.state is CostState.CHARGED else "costs"
        stages = [row.stage for row in rows]
        named = {row.stage: stages.count(row.stage) > 1 for row in rows}
        priced = [row.clause(named=named[row.stage]) for row in rows if row.priced]
        others: list[str] = []
        for row in rows:
            if not row.priced and row.clause(named=named[row.stage]):
                others.append(row.clause(named=named[row.stage]))

            if row.ceiling_dollars > row.dollars:
                others.append(row.up_to(self.ceiling_dollars))
        if len(priced) > 1:
            opening = f"This run {verb} {money(self.dollars)}: {', and '.join(priced)}"
        elif priced:
            opening = f"This run {verb} {priced[0]}"
        else:
            opening, others = f"This run {others[0]}", others[1:]
        return "".join([opening, *(f", and {clause}" for clause in others), "."])


UNPRICED: Cost = Cost(
    state=CostState.ESTIMATE,
    sections=(),
    characters=0,
    seconds=0.0,
    dollars=0.0,
    ceiling_dollars=0.0,
    billing=BillingBasis.UNDECLARED,
    dollars_per_1000_characters=0.0,
    dollars_per_minute=0.0,
    price_key=None,
    averaged=False,
    price_layer=Layer.DEFAULT,
    stages=(),
)
"""The cost of a run that never opened: nothing bought, on a bill nobody declared, at a rate nobody stated."""


def money(dollars: float) -> str:
    """An amount in US dollars as a price is written, to the cent, and never as a negative zero.

    The amount is rounded to the cent first and then has 0.0 added, which turns -0.0 into 0.0, so a
    zero or an amount that rounds to one reads $0.00 whatever its sign.
    """
    return f"${round(dollars, DOLLAR_DIGITS) + 0.0:.{DOLLAR_DIGITS}f}"


CENT = 0.01
"""Truth: a cent in US dollars, which is the smallest amount anybody is charged."""

DOLLAR_DIGITS = 2
"""Truth: a price in dollars is read to the cent, which is the smallest unit anybody is charged."""

RATE_DIGITS = 4
"""Truth: the significant digits a rate under a cent is written to, so a cheap plan's rate never reads as free."""

NANODOLLAR = Decimal("1e-9")
"""Truth: below any amount a declared rate of at most 4 decimals bills over a millisecond count, which is about
1.7e-9, so a sum of float charges settled here loses their float noise and never a real fraction of a cent."""


def up_to_the_cent(amounts: Iterable[float]) -> float:
    """These amounts in US dollars added exactly and rounded up to the cent, which is how every price is stated.

    Each float is read as the decimal it prints as, the sum is settled to the nanodollar, then rounded
    up to the cent, so a figure a host adds from the `*.charged` lines it received comes to the same
    cent. Rounding up means a price is never below what a run can pay. A sum of nothing is 0, never -0.
    """
    exact = sum((Decimal(repr(amount)) for amount in amounts), Decimal(0))
    settled = exact.quantize(NANODOLLAR, rounding=ROUND_HALF_EVEN)
    return float(settled.quantize(Decimal(1).scaleb(-DOLLAR_DIGITS), rounding=ROUND_CEILING) + Decimal(0))


def rate_money(dollars: float) -> str:
    """A rate in US dollars, to the cent unless it is under one, when its own digits are kept.

    A rate under a cent, written to the cent, would read as free, so a rate that small keeps its
    significant digits.
    """
    if dollars == 0 or dollars >= CENT:
        return money(dollars)
    return f"${dollars:.{RATE_DIGITS}g}"


class Word(Model):
    """One spoken word with its start and its end, on its take's own clock in a words file and on its section clock
    in a result."""

    word: str = Field(description="The word as the script spells it.")
    start: float = Field(
        ge=0,
        description="When the word starts, in seconds: on the take's own clock in a words file, on the section clock "
        "in a result.",
    )
    end: float = Field(
        ge=0,
        description="When the word ends, in seconds: on the take's own clock in a words file, on the section clock "
        "in a result.",
    )


class Program(Model):
    """One program a project names, which `[record] programs` decides whether `record` starts."""

    named_by: str = Field(description="What names the program, such as section 3's render_command.")
    command: tuple[str, ...] = Field(description="The words as decktalk.toml writes them, placeholders and all.")
    section: int = Field(ge=0, description="The section whose render_command it is.")

    @property
    def shown(self) -> str:
        """The words as the TOML array that names them, so a reader sees the exact argv, one string per word."""
        return json.dumps(self.command, ensure_ascii=False)


class Result(Model):
    """What every call returns, with the four keys every result reserves.

    A subclass adds its own fields at the top level, because the JSON is one flat object and a
    reader derives every count it wants from the arrays it already has.
    """

    reports_findings: ClassVar[bool] = False
    """True when the command answering with this can report a judgement, so it takes --fail-on and --allow."""

    spends: ClassVar[bool] = False
    """True when the command answering with this can buy something, so it takes `--spend` and `--max-cost`."""

    schema_: Literal[1] = Field(SCHEMA, alias="schema", description="The shape version of this object.")
    ok: bool = Field(
        description=(
            "True when the command ran and judged nothing its threshold fails on, which is the one "
            "--fail-on and --allow set, so it is true exactly when the command exits 0."
        )
    )
    findings: tuple[Finding, ...] = Field((), description="Every judgement this call made, in the order it made them.")
    error: ErrorInfo | None = Field(
        None,
        description=(
            "Filled when the command could not run, or when a run stopped or was refused after it made something "
            "and carries its own result, and null otherwise."
        ),
    )


class ErrorResult(Result):
    """What a refused command line fills, which carries the refusal and nothing else.

    A command that never ran has no fields of its own to report, so this is the base exactly, and it
    is the one result a caller meets without having reached a command's implementation.
    """


class InstalledTool(Model):
    """One tool this machine holds or has just fetched."""

    tool: str = Field(description="What the tool is called, such as ffmpeg or chromium.")
    version: str | None = Field(None, description="The version this machine holds, or null when it cannot be read.")
    path: ProjectPath | None = Field(None, description="Where the tool is, or null when it is not there.")
    fetched: bool = Field(False, description="True when this run downloaded it rather than finding it.")


class TurnStatus(Model):
    """One turn of a spoken section: the voice that reads it and what the disk holds for it."""

    turn: int = Field(ge=1, description="The turn of its section, counted from one.")
    voice: str = Field(description="The voice that reads this turn, by its name in decktalk.toml.")
    take_state: TakeState = Field(description="What the disk holds for this turn.")
    take_reason: str = Field(
        description="The clause a TAKE_MISSING finding says after because, for a reader: dispatch on take_state."
    )


class SectionStatus(Model):
    """What one section has and what it still needs, as `status` reads it off disk."""

    section: SectionNumber
    key: SectionKey
    kind: SectionKind = Field(description="Whether the section plays a recorded page or a supplied clip.")
    source: str = Field(description="The page or the file this section plays.")
    take_state: TakeState | None = Field(
        description=(
            "What the disk holds for this spoken section, or null for a clip or when the take states could not be read."
        )
    )
    take_reason: str | None = Field(
        description="The clause a TAKE_MISSING finding says after because, for a reader: dispatch on take_state. "
        "A section of several turns names the turn its worst state is in and the voice that reads it."
    )
    turns: tuple[TurnStatus, ...] = Field(
        description="Every turn of this spoken section in order, or none for a clip or when the take states could "
        "not be read."
    )
    voices: tuple[str, ...] = Field(
        description="The voices that read this section, in the order its turns name them, each once."
    )
    recorded: bool = Field(description="True when a recording of this section is on disk.")
    assembled: bool = Field(description="True when this section has been assembled into the film.")
    recording_stale: bool = Field(
        description="True when the recording on disk no longer matches what the project says."
    )


class LiveRun(Model):
    """One unfinished run that holds the build directory, which is how a caller finds a background build."""

    run: RunId
    events_file: ProjectPath = Field(description="The events file that run appends to, project-relative.")
    started: datetime = Field(description="When the run opened.", json_schema_extra=VOLATILE)
    stage: Stage | None = Field(None, description="The stage that run was last in, or null before the first.")


BYTES_PER_MB = 1_000_000
"""Truth: how many bytes a megabyte is in a sentence that sizes files, which is the decimal unit a file
browser shows."""


MB_SHOWN_FROM = 0.1
"""Truth: the smallest share of a megabyte that a size written to one place shows as more than nothing, so a
smaller size is written in kilobytes."""


def sized(count: int) -> str:
    """A number of bytes as a file browser shows it: megabytes to one place, then kilobytes, then bytes."""
    if count < 1000:
        return counted(count, "byte")
    if count < MB_SHOWN_FROM * BYTES_PER_MB:
        return f"{count / 1000:.0f} KB"
    return f"{count / BYTES_PER_MB:.1f} MB"


class UnplayedTakes(Model):
    """The takes in the takes directory that no section plays, which DeckTalk lists and never deletes.

    A take is a paid record, so one the script has moved on from stays where it is until its author
    removes it with `git rm`. A take counts as played when the take index names it or when a section's
    current text, voice and settings name it, so a take the film still plays is never offered.
    """

    directory: ProjectPath = Field(description="The takes directory these files are in, project-relative.")
    takes: int = Field(ge=0, description="How many takes no section plays, each its audio and its words file.")
    aligned: int = Field(ge=0, description="How many aligned words files under aligned/ no section plays.")
    bytes: int = Field(ge=0, description="How many bytes every file listed here holds, added up.")
    files: tuple[ProjectPath, ...] = Field(
        (), description="Every file no section plays, project-relative and sorted, which is what git rm is given."
    )

    @property
    def sentence(self) -> str | None:
        """What a reader is told about these files, or None when there are none."""
        if not self.files:
            return None
        named = [counted(self.takes, "take")] if self.takes else []
        named += [counted(self.aligned, "aligned words file")] if self.aligned else []
        return (
            f"{' and '.join(named)} in {self.directory.as_posix()}/ that no section plays ({sized(self.bytes)}). "
            "DeckTalk never deletes from the takes directory, so remove the ones you no longer want with git rm."
        )


class SectionTake(Model):
    """One turn's take: what it cost, how long it runs and what the run did about it."""

    section: SectionNumber
    key: SectionKey
    turn: int = Field(ge=1, description="The turn of its section this take reads, counted from one.")
    voice: str = Field(description="The voice that reads this turn, by its name in decktalk.toml.")

    outcome: TakeOutcome = Field(description="What this run did about this section's take.")
    characters: int = Field(ge=0, description="How many characters of script this take speaks.")
    seconds: float | None = Field(None, ge=0, description="How long the take runs, or null before it exists.")
    file: ProjectPath | None = Field(None, description="The take's audio file, or null before it exists.")
    digest: str = Field(description="The input digest that names the take and decides whether it may be reused.")


class CueTime(Model):
    """One cue resolved against the words its section speaks."""

    id: str = Field(description="The cue's cue id, which is its slide id, a colon and its cue name.")
    phrase: str = Field(description="The phrase in the script this cue lands on.")
    seconds: float | None = Field(None, ge=0, description="When it lands, in seconds after its section starts.")
    nudge_seconds: float = Field(0.0, description="The author's own nudge in seconds, added to the resolved second.")


class SectionCues(Model):
    """One section's cues, each resolved to a second on that section's own clock."""

    section: SectionNumber
    key: SectionKey
    estimated: bool = Field(description="True when the seconds come from estimated words rather than a voiced take.")
    cues: tuple[CueTime, ...] = Field(description="Every cue this section declares, in the order they play.")


class SectionRecording(Model):
    """One section's recording, as the recorder left it."""

    section: SectionNumber
    key: SectionKey
    file: ProjectPath | None = Field(None, description="The recorded video, or null when nothing was recorded.")
    seconds: float = Field(ge=0, description="How long the recording runs.")
    frames: int = Field(ge=0, description="How many frames the recording holds.")
    kept: bool = Field(description="True when the run left an existing recording alone.")


class SoundItem(Model):
    """One score item, which is the music, an ambience bed or a sound effect."""

    name: str = Field(description="What the author calls this item in decktalk.toml.")
    kind: SoundKind = Field(description="Whether this item is music, ambience or an effect.")
    outcome: SoundOutcome = Field(description="What this run did about this item.")
    prompt: str = Field(description="The words the author wrote to describe this item.")
    seconds: float | None = Field(None, ge=0, description="How long the item runs, or null before it exists.")
    file: ProjectPath | None = Field(None, description="The item's audio file, or null before it exists.")


class RenderedSection(Model):
    """One section as it sits in the finished film."""

    section: SectionNumber
    key: SectionKey
    file: ProjectPath = Field(description="The cut this section contributed, project-relative.")
    start_seconds: float = Field(ge=0, description="When this section starts in the film, in seconds.")
    seconds: float = Field(ge=0, description="How long this section runs in the film.")
    substitute: Substitute | None = Field(None, description="What stood in for a missing file, or null.")


class Loudness(Model):
    """What the mixed film measures against the loudness it was mastered to."""

    integrated_lufs: float = Field(description="The film's integrated loudness.")
    true_peak_dbtp: float = Field(description="The film's highest true peak.")
    range_lu: float = Field(ge=0, description="The film's loudness range.")
    target_lufs: float = Field(description="The integrated loudness the mix was aiming at.")


class StartCheck(Model):
    """What the first frame of one section looks like, which is how a black opening is caught."""

    section: SectionNumber
    at_seconds: float = Field(ge=0, description="When this frame sits in the film, in seconds.")
    luma: float = Field(ge=0, description="The frame's brightest pixel, on the luma scale the settings bound.")


class CutCheck(Model):
    """What one cut between two sections sounds like."""

    section: SectionNumber
    at_seconds: float = Field(ge=0, description="When the cut sits in the film, in seconds.")
    speech_dbfs: float = Field(
        description="The loudest any of the section's takes still sounds in the window after its own sound end."
    )
    step_dbfs: float = Field(description="How far the waveform steps across the cut.")


class SeamCheck(Model):
    """One seamless cut: whether the incoming section opens on the picture the outgoing one ended on."""

    section: SectionNumber
    at_seconds: float = Field(ge=0, description="When the seam sits in the film, in seconds.")
    drift_seconds: float = Field(
        description="How far past the cut the outgoing picture was found, in seconds, or 0 when it matched at once."
    )


class CueCheck(Model):
    """One cue measured on the finished film against the word it was promised to."""

    section: SectionNumber
    cue: str = Field(description="The cue's cue id.")
    spoken: float = Field(ge=0, description="When the cue's word is spoken in the film, in seconds.")
    shown: float | None = Field(None, ge=0, description="When the picture changed, or null when it did not.")
    offset_seconds: float | None = Field(None, description="How far the change is from its word, in seconds.")
    change_percent: float | None = Field(None, ge=0, description="How much of the picture changed, as a percent.")
    skipped: SkipReason | None = Field(None, description="Why this cue was not measured, or null when it was.")
    masked_percent: float | None = Field(
        None, ge=0, description="How much of the frame declared motion masked out of this cue, or null when none did."
    )


class MotionCheck(Model):
    """One landing of a declared motion, measured on its own lane against the word it was promised to."""

    section: SectionNumber
    cue: str = Field(description="The cue id the motion lands on.")
    kind: Literal["depart", "arrive"] = Field(description="Whether the motion departs or arrives at this cue.")
    spoken: float = Field(ge=0, description="When the cue's word is spoken in the film, in seconds.")
    shown: float | None = Field(None, ge=0, description="The frame the motion was first or last seen moving, or null.")
    offset_seconds: float | None = Field(None, description="How far the landing is from its word, in seconds.")


class StageRun(Model):
    """One stage of one build, and how it ended."""

    stage: Stage = Field(description="The stage this row is about.")
    outcome: Outcome = Field(description="Whether the stage ran, was kept from the last run, or was skipped.")
    elapsed_seconds: Elapsed


class SettingValue(Model):
    """One settings key with the value in force and the layer that set it."""

    key: str = Field(description="The key's dotted name, such as verify.cue_offset_max_ms.")
    value: JsonValue = Field(description="The value in force for this project on this machine.")
    default: JsonValue = Field(description="The value that would be in force with no override at all.")
    layer: Layer = Field(description="Which layer set the value in force.")
    file: ProjectPath | None = Field(None, description="The file that set it, or null when no file did.")


class LayerValue(Model):
    """One layer's answer for one key, whether or not that layer is the one in force."""

    layer: Layer = Field(description="Which of the five layers this row is.")
    value: JsonValue = Field(description="The value this layer states, or the default when it is the default.")
    file: ProjectPath | None = Field(None, description="The file this layer read, or null when it is not a file.")
    line: int | None = Field(None, ge=1, description="The line in that file, or null.")
    key: str | None = Field(
        None,
        description="The key this row was stated under, when the key it explains inherits it, such as "
        "elevenlabs.stability for a voice's stability.",
    )


class NumberView(Model):
    """One published number a key feeds, with its inputs at the values in force."""

    id: str = Field(description="The number's dotted name, such as verify.probe_width.")
    formula: str = Field(description="The expression this number is, which is what it is published as.")
    reads: dict[str, JsonValue] = Field(description="Every key and constant the formula reads, at its value here.")
    value: JsonValue = Field(description="What the formula works out to at the values in force.")
    candidate: JsonValue | None = Field(None, description="What it would work out to at the candidate, or null.")
    unit: str | None = Field(None, description="The number's true unit, or null when it has none.")
    sentence: str = Field(description="Why this number is not a setting, which opens with its nature.")


class FixOutcome(Model):
    """What happened to one fix a caller asked to apply."""

    code: Code = Field(description="The code of the finding this fix resolves.")
    title: str = Field(description="The fix's own sentence, as the finding published it.")
    applied: bool = Field(description="True when the fix was applied, false when it was left alone.")
    why: str | None = Field(None, description="Why an unapplied fix was left alone, or null when it was applied.")
    files: tuple[ProjectPath, ...] = Field((), description="Every file the fix changed, project-relative.")


class SectionTurn(Model):
    """One turn of a section's words: the voice that reads it and how many of the section's words are its own."""

    turn: int = Field(ge=1, description="The turn of its section, counted from one.")
    voice: str = Field(description="The voice that reads this turn, by its name in decktalk.toml.")
    estimated: bool = Field(description="True when this turn's words are estimates, as a placeholder's are.")
    word_count: int = Field(ge=0, description="How many of the section's words, in order, this turn speaks.")


class SectionWords(Model):
    """One section's spoken words, in seconds after that section starts."""

    section: SectionNumber
    key: SectionKey
    estimated: bool = Field(description="True when the words come from a build with placeholder narration.")
    words: tuple[Word, ...] = Field(description="Every word this section speaks, in the order it speaks them.")
    turns: tuple[SectionTurn, ...] = Field(
        description="Every turn of the section in order, whose word counts divide `words` among them."
    )


class Panel(Model):
    """One frozen moment on the storyboard."""

    section: SectionNumber
    slide: str = Field(description="The slide this panel shows.")
    cue: str | None = Field(None, description="The cue this panel is frozen at, or null for the slide's opening.")
    at_seconds: float = Field(ge=0, description="When this moment sits in its section, in seconds.")
    image: ProjectPath = Field(description="The frozen image, project-relative.")


class InitResult(Result):
    """What `decktalk init` wrote, which is a project that already builds."""

    run: RunId
    written: Written
    root: ProjectPath = Field(description="The project directory this call created.")
    name: str = Field(description="The project's name, which its film is named after.")
    example: str = Field(description="The packaged example this project was written from.")
    skills_written: bool = Field(description="True when the packaged skills were written into the project.")
    voices: tuple[str, ...] = Field(
        description="The voices the project's decktalk.toml declares, the default first, read with no machine "
        "setting or variable."
    )
    programs: tuple[Program, ...] = Field(
        description="Every program the project names, which a build starts only where record.programs allows it."
    )


class InstallResult(Result):
    """What `decktalk install` fetched, and what it found already there."""

    run: RunId
    tools: tuple[InstalledTool, ...] = Field(description="Every tool this machine needs, in the order it checks them.")
    cache: ProjectPath = Field(description="The directory the fetched tools live in.")


class ProviderKey(Model):
    """Whether a run would find the key one shipped provider is bought with, and where, asked and never revealed."""

    provider: str = Field(description="The speech provider DeckTalk ships that the key buys from.")
    variable: str = Field(description="The variable the key is read from.")
    state: ApiKeyState = Field(description="Whether a run would find that variable set.")
    source: KeySource | None = Field(
        None,
        description="Where a run would read it from: the environment, or the project's .env. Null when it is missing.",
    )


class VoiceStatus(Model):
    """One voice the project declares: its provider, whether it is the default, whether it is named, and its bill."""

    name: str = Field(description="The voice's name in decktalk.toml, which a voice direction spells.")
    provider: str = Field(description="The speech provider that reads it.")
    default: bool = Field(description="True for the voice [narration] voice names, which reads every unmarked turn.")
    named: bool = Field(description="True when a voice id names it, without which no take can be matched to it.")
    billing: BillingBasis = Field(description="How its provider bills its takes.")


class DoctorResult(Result):
    """What this machine holds, and what a run on it would use."""

    reports_findings: ClassVar[bool] = True

    run: RunId
    tools: tuple[InstalledTool, ...] = Field(description="Every tool this machine needs, in the order it checks them.")
    cache: ProjectPath = Field(description="The directory the fetched tools live in.")
    python: str = Field(description="The Python this DeckTalk runs on.")
    platform: str = Field(description="The operating system and processor this machine reports.")
    api_keys: tuple[ProviderKey, ...] = Field(
        description="Every key a shipped provider is bought with, whether a run would find it and where. In a "
        "project directory that counts the project's .env, which a run there reads. It names every provider's that "
        "needs one, whichever voices the project declares."
    )


class StatusResult(Result):
    """What is written, what is built, what is stale, and what to do next."""

    run: RunId
    name: str = Field(description="The project's name, which its film is named after.")
    script: ProjectPath = Field(description="The script this project speaks, project-relative.")
    cues_file: ProjectPath = Field(description="The cue file this project resolves, project-relative.")
    sections: tuple[SectionStatus, ...] = Field(description="Every section, in script order.")
    voices: tuple[VoiceStatus, ...] = Field(
        description="Every voice the project declares, the default first, which reads no key."
    )
    film: ProjectPath | None = Field(None, description="The built film, or null when none is built.")

    film_seconds: float | None = Field(None, ge=0, description="How long the built film runs, or null.")
    runs: tuple[LiveRun, ...] = Field(
        (), description="The other run that holds the build directory and has not finished, when there is one."
    )
    unplayed: UnplayedTakes | None = Field(
        None,
        description="The takes in the takes directory that no section plays, or null when the takes each section "
        "plays cannot be named, as when no voice is named.",
    )
    next: NextCommand


class CheckResult(Result):
    """What a judgement before a build found, and what its narration would cost."""

    reports_findings: ClassVar[bool] = True

    run: RunId
    written: Written
    judged: tuple[ProjectPath, ...] = Field(description="Every file and page this call judged, project-relative.")
    pages_opened: bool = Field(description="True when the pages were opened in a browser rather than read as text.")
    frames_compared: bool = Field(description="True when slides were frozen and compared as pictures.")
    cost: Cost = Field(
        description="What the narration of a voiced build would cost, leaving out any sound. Its stages hold the "
        "narration alone."
    )
    storyboard: ProjectPath | None = Field(None, description="The storyboard this call wrote, or null.")


class WordsResult(Result):
    """Every spoken word with its span, which is how a cue phrase is written."""

    run: RunId
    sections: tuple[SectionWords, ...] = Field(description="Every spoken section, in script order.")


class StoryboardResult(Result):
    """The contact sheet of every slide at every cue, which is the checkpoint before anything is bought."""

    reports_findings: ClassVar[bool] = True

    run: RunId
    written: Written
    storyboard: ProjectPath | None = Field(None, description="The storyboard page this call wrote, or null.")
    panels: tuple[Panel, ...] = Field(description="Every frozen moment on that page, in film order.")


class ServeResult(Result):
    """The local origin serving this project's deck."""

    run: RunId
    url: str = Field(description="The origin's base URL, which is where the deck is served.")
    port: int = Field(ge=1, description="The port the origin listens on.")


class ConfigListResult(Result):
    """Every settings key with the value in force and the layer that set it."""

    keys: tuple[SettingValue, ...] = Field(description="Every key, in the order the tables declare them.")


class ConfigGetResult(Result):
    """One settings key with the value in force."""

    setting: SettingValue = Field(description="The key asked for, with the value in force.")


class ConfigSetResult(Result):
    """What a settings write changed, or what it would change on a dry run."""

    written: SettingsWritten
    key: str = Field(description="The key's dotted name.")
    value: JsonValue = Field(description="The value this call wrote.")
    previous: JsonValue = Field(description="The value that file held before, or null when it held none.")
    scope: Scope = Field(description="Which file the write landed in.")
    file: ProjectPath = Field(description=f"The settings file this call acts on: {SETTINGS_FILE}")
    effective: JsonValue = Field(description="The value in force once this call is done, which a higher layer may set.")
    layer: Layer = Field(description="Which layer the value in force comes from, so a shadowed write says it is one.")
    dry_run: bool = Field(description="True when the call reported the change and wrote nothing.")


class ConfigUnsetResult(Result):
    """What a settings removal took out, so the layer below it wins again."""

    written: SettingsWritten
    keys: tuple[str, ...] = Field(description="Every key that file no longer sets, in the order this call named them.")
    previous: JsonValue = Field(description="The value that file held before, or null when it held none.")
    scope: Scope = Field(description="Which file the removal landed in.")
    file: ProjectPath = Field(description=f"The settings file this call acts on: {SETTINGS_FILE}")
    effective: JsonValue = Field(description="The value in force once this call is done, which the layer below sets.")
    layer: Layer = Field(description="Which layer decides the key now, so a variable that still sets it says so.")


class ConfigExplainResult(Result):
    """One setting read whole: what it is, what it does, what may be set, what set it and what it feeds.

    `decktalk.explain` answers with this and `config explain` prints it, so the library and the
    command give one answer about one setting.
    """

    key: str = Field(description="The key's dotted name.")
    type: str = Field(description="The key's type, as the schema names it.")
    sentence: str = Field(description="What this key changes, in one sentence.")
    value: JsonValue = Field(description="The value in force for this project on this machine.")
    default: JsonValue = Field(description="The value that would be in force with no override at all.")
    unit: str | None = Field(None, description="The true unit of the value, or null when it has none.")
    range: str = Field(description="The values this key accepts, as the schema states them.")
    typed_range: str | None = Field(None, description="The wider range the type admits, which is not enforced.")
    scope: Scope = Field(description="Which file this key belongs in.")
    nature: Nature = Field(description="Why this number is a key at all, taste or apparatus.")
    source: Source = Field(description="Where the value is expected to come from.")
    evidence: str | None = Field(None, description="What produces the value, for a stated key.")
    requires: str | None = Field(None, description="A relation to another key or number, enforced at load.")
    see_also: tuple[str, ...] = Field((), description="Keys and published numbers that move with this one.")
    layer: Layer = Field(
        description="Which layer set the value in force, whose file and line are the last of `layers`."
    )
    layers: tuple[LayerValue, ...] = Field(description="Every layer that stated this key, lowest first.")
    environment: str = Field(description="The environment variable that sets this key.")
    decides: tuple[Code, ...] = Field((), description="The findings whose verdict this key moves.")
    numbers: tuple[NumberView, ...] = Field((), description="The published numbers this key feeds, worked out here.")
    candidate: JsonValue | None = Field(None, description="The value asked about, or null when none was.")
    clamped: tuple[str, ...] = Field(
        (), description="Every cue in this project the candidate, or the value in force, clamps."
    )
    measured: bool = Field(description="True when this project's resolved cue times were there to read.")
    hazard: str | None = Field(None, description="What a value at the edge of the range risks, or null.")
    docs: str = Field(description="The docs page for this key.")


class NarrateResult(Result):
    """What the voice was asked for, what it returned and what the run kept."""

    reports_findings: ClassVar[bool] = True
    spends: ClassVar[bool] = True

    run: RunId
    written: Written
    spend: bool = Field(description=SPEND)
    sections: tuple[SectionTake, ...] = Field(description="Every section this run considered, in script order.")
    cost: Cost = Field(description="What this run cost, or would have cost.")
    takes: ProjectPath = Field(description="The take index this run wrote, project-relative.")
    elapsed_seconds: Elapsed


class CueResult(Result):
    """Every cue phrase resolved to a second on its section's clock."""

    reports_findings: ClassVar[bool] = True

    run: RunId
    written: Written
    sections: tuple[SectionCues, ...] = Field(description="Every section that declares a cue, in script order.")
    file: ProjectPath | None = Field(None, description="The cue times this run wrote, or null when it wrote none.")
    elapsed_seconds: Elapsed


class RecordResult(Result):
    """Every section the recorder touched, in the order it touched them."""

    reports_findings: ClassVar[bool] = True

    run: RunId
    written: Written
    sections: tuple[SectionRecording, ...] = Field(description="Every section this run considered, in script order.")
    elapsed_seconds: Elapsed


class ScoreResult(Result):
    """Every score item, and whether this run planned, kept or generated it."""

    reports_findings: ClassVar[bool] = True
    spends: ClassVar[bool] = True

    run: RunId
    written: Written
    spend: bool = Field(description=SPEND)
    items: tuple[SoundItem, ...] = Field(description="Every item, in the order decktalk.toml declares them.")
    cost: Cost = Field(description="What this run cost, or would have cost.")
    elapsed_seconds: Elapsed


class AssembleResult(Result):
    """The finished film and everything written beside it."""

    reports_findings: ClassVar[bool] = True

    run: RunId
    written: Written
    film: ProjectPath = Field(description="The finished film, project-relative.")
    film_seconds: float = Field(ge=0, description="How long the finished film runs.")
    sections: tuple[RenderedSection, ...] = Field(description="Every section as it sits in the film, in film order.")
    loudness: Loudness | None = Field(None, description="What the mix measured, or null when it was not measured.")
    elapsed_seconds: Elapsed


class VerifyResult(Result):
    """Every start, cut, seam and landing measured on the finished film."""

    reports_findings: ClassVar[bool] = True

    run: RunId
    film: ProjectPath = Field(description="The film this call measured, project-relative.")
    film_seconds: float = Field(ge=0, description="How long that film runs.")
    starts: tuple[StartCheck, ...] = Field((), description="The first frame of every section, in film order.")
    cuts: tuple[CutCheck, ...] = Field((), description="Every cut between two sections, in film order.")
    seams: tuple[SeamCheck, ...] = Field((), description="Every seamless cut, in film order.")
    cues: tuple[CueCheck, ...] = Field((), description="Every cue measured against its word, in film order.")
    motions: tuple[MotionCheck, ...] = Field(
        (), description="Every landing of every declared motion, measured on its own lane, in film order."
    )
    elapsed_seconds: Elapsed


class BuildResult(Result):
    """A whole run: which stages ran, how each ended, what it cost and what it left behind."""

    reports_findings: ClassVar[bool] = True
    spends: ClassVar[bool] = True

    run: RunId
    written: Written
    stages: tuple[StageRun, ...] = Field(description="Every stage this run planned, in run order.")
    spend: bool = Field(description=SPEND)
    cost: Cost = Field(description="What this run cost, or would have cost.")
    film: ProjectPath | None = Field(None, description="The finished film, or null when the run made none.")
    stopped_at: Stage | None = Field(
        None,
        description="The stage whose findings stopped the run, or null when it ran through.",
    )
    elapsed_seconds: Elapsed


class ClipResult(Result):
    """A span of one built section, cut into its own file."""

    run: RunId
    written: Written
    section: SectionNumber
    file: ProjectPath = Field(description="The clip this call wrote, project-relative.")
    words_file: ProjectPath = Field(description="The clip's own words file, project-relative.")
    start_seconds: float = Field(ge=0, description="The first frame's time in the section, in seconds.")
    end_seconds: float = Field(ge=0, description="The time just after the last frame, in seconds.")
    seconds: float = Field(ge=0, description="How long the clip runs, including its hold.")
    hold_seconds: float = Field(ge=0, description="How long the last frame is held after the span.")
    gain_db: float = Field(description="How much the clip's audio was lifted or cut.")
    estimated: bool = Field(description="True when the words come from a build with placeholder narration.")


class ApplyResult(Result):
    """What applying a set of fixes changed, and what it left alone."""

    run: RunId
    written: Written
    fixes: tuple[FixOutcome, ...] = Field(description="Every fix this call considered, in the order it met them.")


RESULTS: dict[str, type[Result]] = {
    re.sub(r"(?<=[a-z])(?=[A-Z])", "-", kind.__name__.removesuffix("Result")).lower(): kind
    for kind in sorted(Result.__subclasses__(), key=lambda kind: kind.__name__)
}
"""Every result by the name `decktalk schema NAME` prints it under, which is its command's own name.

The name is spelled from the class, so `ConfigExplainResult` is `config-explain`. It is read when this
module loads, so a result declared anywhere else never joins it.
"""


__all__ = [
    "Program",
    "ApiKeyState",
    "ApplyResult",
    "AssembleResult",
    "BillingBasis",
    "BuildResult",
    "CheckResult",
    "ClipResult",
    "ConfigExplainResult",
    "ConfigGetResult",
    "ConfigListResult",
    "ConfigSetResult",
    "ConfigUnsetResult",
    "Cost",
    "CostState",
    "CueCheck",
    "CueResult",
    "CueTime",
    "CutCheck",
    "DoctorResult",
    "ErrorInfo",
    "ErrorResult",
    "FixOutcome",
    "InitResult",
    "InstallResult",
    "InstalledTool",
    "KeySource",
    "Layer",
    "LayerValue",
    "LiveRun",
    "Loudness",
    "MotionCheck",
    "NarrateResult",
    "Nature",
    "NumberView",
    "Outcome",
    "Panel",
    "ProviderKey",
    "RecordResult",
    "RenderedSection",
    "Result",
    "Scope",
    "ScoreResult",
    "SeamCheck",
    "SectionCues",
    "SectionKind",
    "SectionRecording",
    "SectionStatus",
    "SectionTake",
    "SectionTurn",
    "SectionWords",
    "ServeResult",
    "SettingValue",
    "SkipReason",
    "SoundItem",
    "SoundKind",
    "SoundOutcome",
    "Source",
    "StageCost",
    "StageRun",
    "StartCheck",
    "StatusResult",
    "StoryboardResult",
    "Substitute",
    "TakeOutcome",
    "TakeState",
    "TurnStatus",
    "UNPRICED",
    "UnplayedTakes",
    "VerifyResult",
    "VoiceStatus",
    "Word",
    "WordsResult",
]
