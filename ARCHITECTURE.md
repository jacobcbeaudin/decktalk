# Architecture

DeckTalk turns four text files into one mp4 in which every picture lands on the word that
introduces it. This note is for someone about to change the code. It says how the code is arranged
and why. [CONTRIBUTING.md](CONTRIBUTING.md) has the commands and the generated module tree.
[docs.decktalk.ai](https://docs.decktalk.ai) documents the product.

## The one idea

Every take ends with a start and an end time for every word. The voice supplies them, or an aligner
times the take's audio against the script. That list is the only clock in the system, and every
other time is derived from it. A cue names a phrase and never a second. A rewritten sentence moves
every picture after it, and nobody edits a timeline.

It also makes the film checkable. `verify` knows which word a reveal follows, so a late reveal is a
measured number under the code `CUE_OFF`.

The idea rules out four things.

- A voice with no word times supplies no clock of its own. An aligner times its audio against the
  script.
- A cue cannot sit between words that are never spoken. A picture that belongs to no phrase has to
  earn one in the script.
- A section with no narration resolves no cues. `cue` reports each one as `CUE_UNRESOLVED`.
- No attribute on a deck page says when a cue fires. The page owns what a thing looks like and
  means. `cues.json` owns when it happens.

A voice or an aligner that returned phoneme or character times would widen what a cue may name.

## The command line is the instruction set

DeckTalk is written to be operated by a coding agent. The settings and the page attributes are what
it changes, and each one is named, documented, ranged and defaulted. Every published name has one home in the code, and
every rendering of it is generated from that home. The help and the schemas print the whole set
without running a stage, as
[the four calls](https://docs.decktalk.ai/agents/agents-md#the-four-calls-that-tell-an-agent-everything)
describes.

## The six stages

Each stage is one command, one package and one result class. `PIPELINE` in
`src/decktalk/pipeline.py` declares the order, what each stage reads and writes, and why it sits
there. Nothing else declares the order. Four things read that table:

- the precondition check
- the validation of `--from`, `--to` and `--skip`
- the hint on a `NOT_BUILT` error
- the next step `status` reports

[How it works](https://docs.decktalk.ai/concepts/how-it-works#the-six-stages) shows the table to an
author.

The stages are split by the artifact each one writes. Two steps are one stage when the second only ever reads
what the first has just written. Judging a recording for black frames and a short length belongs to
`record`, which owns the file. No run can judge a recording and then assemble it anyway.

`narrate` and `score` are the stages that buy. `score` reads nothing an earlier stage wrote, and it
still runs fourth. With `score` after `record`, `decktalk build --no-spend --to record` is the draft
loop: it buys nothing, records every page and never reaches `score`.

`check` is a command and not a stage. A stage is a step the next step consumes, and nothing `check`
writes is a member of `Artifact`. `check` is a judgement an author or an agent runs as often as
they like, in any order, before anything is built. `verify` stays a stage because every build ends
by measuring the film it made.

Every cache is keyed by a digest of content that also names the engine. A cached file is never
reused after a copy, a checkout or an upgrade has changed what made it. A take, a section video and a frozen frame each have
such a key. A build that finds nothing moved reports `assemble` and `verify` as `kept`.
[Rebuild one section](https://docs.decktalk.ai/guides/rebuild-one-section#what-makes-a-take-stale)
lists what enters the key of a take and of a recording. `build/.lock` is an operating system lock. A writer that dies releases
it with no cleanup.

`tests/contract/test_imports.py` names every import that points sideways between stages, each with
its reason. Every one is `build` or `check` calling the stages it orchestrates, or a stage asking
its neighbour for a rule that neighbour owns.

## The five layers

`src/decktalk` is five layers deep: vocabulary, models, leaves, sdk and cli. A module may import
from a strictly lower rank, or from inside its own package, and from nothing else. The module tree
in [CONTRIBUTING.md](CONTRIBUTING.md#layout) lists every module under its layer.

One table gives every top-level module a rank, and one comparison enforces the layer and the order
inside it. `scripts/build_contributing.py` writes the module tree from the same table. The test
walks the AST, so an import inside a function body counts as much as one at the top of a file.
`project` ranks above `stages` because it calls the stages.

The rule buys two things.

- A speech provider is built from a `SpeechContext` and never from a project. The speech boundary
  sits in the leaves, and a layer test refuses a vendor name above `speech/`.
- The command line renders from the result objects alone. It imports no stage and knows no result's
  shape.

## What every call returns

Every call returns a frozen Pydantic model. The object is flat, with no wrapper and no nesting, so
a caller dispatches on it without learning a second contract.
[The JSON contract](https://docs.decktalk.ai/agents/json) lists the reserved keys, the finding and
the fix. `tests/contract/test_results.py` holds one table of command, callable, result and driver.

A finding is a judgement the caller reads and never an error. No code spells its own severity: a
closed enum publishes each severity with its own sentence. `build` reads the `--fail-on` threshold
to decide when to stop. When a stage's findings reach that threshold, the run ends before the next stage starts. The
result still comes back with its findings, its spend and `stopped_at`.

An error means DeckTalk could not run and nothing was judged. `src/decktalk/errors.py` holds the
codes, the classes and one mapping table between them. A test checks that `USAGE` and
`INTERNAL` are the only codes raised nowhere outside `cli/`. [Exit codes](https://docs.decktalk.ai/reference/cli#exit-codes)
lists the exit code of each.

## One stream of progress

Every top-level call opens a run and writes to one event stream. The stream lives on the machine
and not on a project. Installing a toolchain and reporting on a machine hold no project, and a
project-only stream would leave `--events` silent on both. A project's `events` is that stream
filtered to the runs the project opened.

`run.start` carries the path the lines are appended to. The stream and the file cannot disagree.
Kept, skip and fail are not event names: `stage.done` and `section.done` carry an `outcome`, and a
caller reads one field. Nothing in the library prints. The command line subscribes and renders.
[The event stream](https://docs.decktalk.ai/agents/json#the-event-stream) documents the lines.

## The settings

The `settings` package publishes every setting with its default, safe range, unit, scope, nature,
environment name and the judgements it moves. The loader refuses a value outside the published
range and names the file and the line that wrote it. A key is project-scoped or machine-scoped.
[Which value wins](https://docs.decktalk.ai/reference/configuration#which-value-wins) lists the
layers of each scope.

No flag duplicates a settings key. `--set table.key=value` is the last layer and goes through the
same loader with the same refusal. The loader routes each pair to its own scope, so the command
line never has to know which layer a key belongs to.

A number that is deliberately not a setting is published too, with the formula that derives it.
`tests/contract/test_numbers.py` holds that rule against a per-file baseline that only shrinks.

## The page attributes are the second surface

An element has four moments, and every moment names a cue local to its slide. The runtime
qualifies that name into a cue id. `src/decktalk/runtime/src/contract.ts` is the one home of every
attribute, with its values, range, default, warning code and motion span. `src/decktalk/page.py` is
generated from it, so Python and the page cannot disagree about a name or a bound.

An attribute survives only when its value can change a judgement or be named by a finding. The
rows that do neither are a closed list in the registry, each with the sentence that says why.

`decktalk-runtime.js` and `decktalk-probe.js` are compiled from the same sources by a pinned
esbuild and committed. `scripts/build_runtime.py --check` holds them to their sources.
`contract.json` is committed as the intermediate. Everything after it is pure Python, and that half
of the check runs on three platforms.

## Why the cuts land

The recorder owns time. It holds the page's clock still and steps the section clock to `k / fps`
for each frame `k`, then captures what the page shows. Frame `k` of a recording is the page at
second `k / fps` by construction. Everything after that is arithmetic on frames, and none of it
reads a wall clock.
[The recorder steps the clock](https://docs.decktalk.ai/decisions/the-recorder-steps-the-clock)
gives the reasoning.

## A host that runs other people's projects

The library is also the engine of a service that renders decks strangers wrote. These rules in
the code keep such a deck away from the service's key and files.

- **The host builds the machine.** `Machine.from_environment()` is the only reading of the process
  environment, and `Machine.of` reads nothing. Such a machine reads no project's `.env`. Every base
  URL is machine-scoped. A key and a script go only to hosts the host named.
- **An untrusted page is sealed.** Under `record.page_policy = "untrusted"` Chromium runs with its
  sandbox on or not at all. The browser gets a scrubbed environment under both policies.
- **The key never shares a run with a stranger's page.** Each row of `PIPELINE` says whether its
  stage `holds_api_key` or `opens_pages`. No row is both. A host runs `Stage.keyed_stages()` in
  a process that holds the key, and `Stage.keyless_stages()` with `check` and `storyboard` in one
  that holds none. A run that may spend refuses to open an untrusted page.

[Trust](https://docs.decktalk.ai/reference/trust) describes the policies, and
[the Python API](https://docs.decktalk.ai/reference/python-api#running-decktalk-inside-a-service)
is the contract a host builds on.

## Who reads what

An author reads the tables the command line prints on a terminal. An agent reads the JSON, the
schemas and the help. The packaged skills carry only the craft a command line cannot say.
Everything mechanical is generated, so a page cannot describe a flag that is not there.

The notes in [`docs/decisions/`](docs/decisions/) give the reasoning behind the choices that are not
obvious from the code.
