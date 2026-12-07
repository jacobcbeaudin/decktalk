# Architecture

This note is for someone about to change the code. It says how the code is arranged and why.
[CONTRIBUTING.md](CONTRIBUTING.md) has the commands and the generated module tree.
[docs.decktalk.ai](https://docs.decktalk.ai) documents the product.

## The one idea

Every take ends with a start and an end time for every word. The voice supplies them, or an aligner
times the take's audio against the script. Every other time in a build is computed from those word
times. A cue is a phrase in the script, not a second. When a sentence changes, every picture after
it moves with it.

`verify` knows which word each reveal follows, so it measures a late reveal and reports it as
`CUE_OFF`.

The idea has four consequences.

- A voice that returns no word times needs an aligner.
- A cue cannot fall between words that are never spoken. A picture with no phrase needs one added
  to the script.
- A section with no narration resolves no cues. `cue` reports each one as `CUE_UNRESOLVED`.
- No attribute on a deck page says when a cue fires. `cues.json` says when.

A voice or an aligner that returned phoneme or character times would let a cue point at something
smaller than a word.

## Published names

A coding agent operates DeckTalk through its settings and its page attributes. Each published name
has one home in the code, and the help, the schemas and the reference pages are generated from that
home.
[The four calls](https://docs.decktalk.ai/agents/agents-md#the-four-calls-that-tell-an-agent-everything)
lists the commands that print them.

## The six stages

Each stage is one command, one package and one result class. `PIPELINE` in
`src/decktalk/pipeline.py` is the only declaration of the order and of what each stage reads and
writes. Four things read it:

- the precondition check
- the validation of `--from` and `--to`
- the hint on a `NOT_BUILT` error
- the next step `status` reports

[How it works](https://docs.decktalk.ai/concepts/how-it-works#the-six-stages) shows the table to an
author.

The stages are split by the artifact each one writes. Two steps are one stage when the second only
reads what the first has just written. `record` checks its own recordings for black frames and a
short length, so no run can assemble a recording that was not checked.

`narrate` and `score` are the stages that buy. `score` reads no artifact and still runs fourth,
after `record`. `decktalk build --no-spend --to record` is then a draft loop that records every
page and never reaches `score`.

`check` is a command and not a stage, because nothing it writes is a member of `Artifact`. An
author runs it at any time, before anything is built. `verify` is a stage because every build ends
by measuring the film it made.

`engine_digest` in `src/decktalk/artifacts/stored.py` keys a kept artifact by file contents and the
engine version. A copy or a checkout keeps the artifact, and an upgrade builds it again. A build
that finds no change reports `assemble` and `verify` as `kept`. A take has its own digest, which
[Rebuild one section](https://docs.decktalk.ai/guides/rebuild-one-section#what-makes-a-take-stale)
lists. `build/.lock` is an operating system lock, so a writer that dies releases it.

`tests/contract/test_imports.py` lists every import that points sideways between stages, each with
its reason.

## The five layers

`src/decktalk` has five layers: vocabulary, models, leaves, sdk and cli. A module may import from a
lower rank or from inside its own package. The module tree in
[CONTRIBUTING.md](CONTRIBUTING.md#layout) lists every module under its layer.

`RANKS` in `tests/contract/test_imports.py` gives every top-level module a rank, and
`scripts/build_contributing.py` writes the module tree from the same table. The test walks the AST,
so an import inside a function body counts. `project` ranks above `stages` because it calls the
stages.

Two things follow from the rule.

- A speech provider is built from a `SpeechContext` and not from a project. A test in the same file
  refuses a vendor name in any module above `speech/`.
- The command line renders from the result objects. It imports no stage.

## What every call returns

Every call returns a frozen Pydantic model with no wrapper around it.
[The JSON contract](https://docs.decktalk.ai/agents/json) lists the reserved keys, the finding and
the fix. `tests/contract/test_results.py` has one table of command, callable, result and driver.

A finding is a judgement about the project and is not an error. `build` stops before the next stage
when a stage's findings reach the `--fail-on` threshold. The result still has its findings, its
spend and `stopped_at`.

An error means DeckTalk could not run or did not finish. `src/decktalk/errors.py` has the codes,
the exception classes and the exit code of each. `USAGE` and `INTERNAL` have no class, because no
library call raises either.
[Exit codes](https://docs.decktalk.ai/reference/cli#exit-codes) lists them.

## One stream of progress

Every top-level call opens a run and writes to one event stream. The stream belongs to the machine,
because `install` and `doctor` have no project. A project's `events` is that stream filtered to the
runs the project opened.

`run.start` has the path of the file the lines are appended to. `stage.done` and `section.done`
have an `outcome` field, so there is no separate event for kept, skipped or failed. The library
prints nothing. The command line subscribes and renders.
[The event stream](https://docs.decktalk.ai/agents/json#the-event-stream) documents the lines.

## The settings

The `settings` package publishes every setting with its default, range, unit, scope and environment
variable. The loader refuses a value outside the range and gives the file and the line. A key is
project-scoped or machine-scoped.
[Which value wins](https://docs.decktalk.ai/reference/configuration#which-value-wins) lists the
layers of each scope.

No flag duplicates a settings key. `--set table.key=value` is the last layer and goes through the
same loader, which sends each pair to its own scope.

A number that is deliberately not a setting is published too, with its formula.
`tests/contract/test_numbers.py` checks that against a per-file baseline.

## The page attributes

`src/decktalk/runtime/src/contract.ts` is the home of every page attribute, with its values, range,
default and warning code. `src/decktalk/page.py` is generated from it, so Python and the page agree
on every name and bound.

`decktalk-runtime.js` and `decktalk-probe.js` are compiled from the same sources by a pinned
esbuild and committed. `scripts/build_runtime.py --check` compares them with their sources.
`contract.json` is committed as the intermediate, and everything after it is pure Python.

## Why the cuts land

The recorder holds the page's clock still. For each frame `k` it steps the section clock to
`k / fps` and captures what the page shows. Frame `k` of a recording is the page at second `k / fps`.
Every later step counts frames and reads no wall clock.
[The recorder steps the clock](https://docs.decktalk.ai/decisions/the-recorder-steps-the-clock)
gives the reasoning.

## A host that runs other people's projects

A service can use the library to render decks that strangers wrote. Three rules in the code keep
such a deck away from the service's key and files.

- **The host builds the machine.** `Machine.from_environment()` is the only place that reads the
  process environment. A machine built with `Machine.of` reads nothing from the process, and reads
  a project's `.env` only when the host asks. Every base URL is machine-scoped, so a key and a script go only to hosts the host chose.
- **An untrusted page is sealed.** Under `record.page_policy = "untrusted"` Chromium runs with its
  sandbox on or not at all. The browser gets a scrubbed environment under both policies.
- **The key and a stranger's page never share a run.** Each row of `PIPELINE` says whether its
  stage `holds_api_key` or `opens_pages`, and no row is both. A host runs `Stage.keyed_stages()` in
  a process with the key. It runs `Stage.keyless_stages()`, `check` and `storyboard` in a process
  without it. A run that may spend refuses to open an untrusted page.

[Trust](https://docs.decktalk.ai/reference/trust) describes the policies, and
[the Python API](https://docs.decktalk.ai/reference/python-api#running-decktalk-inside-a-service)
is the contract a host builds on.

The notes in [`docs/decisions/`](docs/decisions/) give the reasoning behind the choices that are not
obvious from the code.
