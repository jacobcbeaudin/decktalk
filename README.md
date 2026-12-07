# DeckTalk

**Every picture lands on its word, and you edit the video like a doc.**

DeckTalk turns a Markdown script and plain HTML slides into one narrated mp4. ElevenLabs voices it, in a stock voice or a clone of your own. It is for people who make technical tutorials, product demos and lessons, and for the coding agents that help them.

[![PyPI version](https://img.shields.io/pypi/v/decktalk?style=flat-square&label=pypi&labelColor=0a0a0a&color=f2b441)](https://pypi.org/project/decktalk/)
[![Python versions](https://img.shields.io/pypi/pyversions/decktalk?style=flat-square&label=python&labelColor=0a0a0a&color=f2b441)](https://pypi.org/project/decktalk/)
[![CI on main](https://img.shields.io/github/actions/workflow/status/jacobcbeaudin/decktalk/ci.yml?branch=main&style=flat-square&label=ci&labelColor=0a0a0a)](https://github.com/jacobcbeaudin/decktalk/actions/workflows/ci.yml?query=branch%3Amain)
[![License Apache-2.0](https://img.shields.io/pypi/l/decktalk?style=flat-square&label=license&labelColor=0a0a0a&color=f2b441)](https://github.com/jacobcbeaudin/decktalk/blob/main/LICENSE)

<!-- x-release-please-start-version -->

[![A moment from the film Follows. A built film plays an invoice app, and its Share button lights the instant the word "Share" is said, while the waveform below marks each spoken word as it lands.](https://raw.githubusercontent.com/jacobcbeaudin/decktalk/v0.7.0-rc1/assets/follows.gif)](https://decktalk.ai/films/follows)

<!-- x-release-please-end -->

DeckTalk built the film [Follows](https://decktalk.ai/films/follows) from text files. It has two voices in conversation, a demo that clicks on the word it hears, and a rebuild that voices only the one changed word. Watch it with the sound on, then build your own below.

## Make your first video

```console
uv tool install decktalk
decktalk init my-lesson && cd my-lesson
decktalk build --no-spend
```

The first line installs DeckTalk from PyPI with [uv](https://docs.astral.sh/uv/). `pipx install decktalk` and `pip install decktalk` work on a machine with Python 3.12 or later, and the [quickstart](https://docs.decktalk.ai/quickstart#part-1-install) covers all three.

`decktalk init` writes a starter of three sections that already builds. The build with `--no-spend` needs no account and spends nothing. It makes the whole film, captions and chapters included, with a click on every word where the voice would be. It prints this line, and one `TAKE_MISSING` for each turn that has no voiced take yet. In the starter that is one per section.

<!-- sample: build-built-line, decktalk build --no-spend, on a fresh decktalk init my-lesson, the Built line -->
```text
       Built build/final/my-lesson.mp4, $0.00, 3 findings
```

The first build downloads Chromium and ffmpeg, one time per machine. On Linux, run `decktalk install` first: it adds the system libraries Chromium needs. In CI or from an agent, run `decktalk install` first as well. A command timeout can cut off a download that starts inside a build. [Requirements](https://docs.decktalk.ai/requirements#what-decktalk-downloads) gives the sizes.

To hear your own voice, copy `.env.example` to `.env` and fill in your ElevenLabs API key. Set `[voices.narrator] id` in `decktalk.toml` to your voice id, and run `decktalk build --spend --max-cost 1`. `decktalk check` prices the narration before anything is bought. The [quickstart](https://docs.decktalk.ai/quickstart) walks each step with its output.

## A short tour

### The four files in a project

- `script.md` holds what the voice says.
- `decktalk.toml` ties each section to a page, to a clip of your own or to a program that draws it.
- `cues.json` names the spoken phrase each moment on the page waits for.
- A page in `deck/` holds the slides as plain HTML.

One cue id ties them together. In the starter, the slide `1.1` declares a moment called `title`, and `cues.json` says that moment waits for the words "This is DeckTalk".

```html
<template data-slide="1.1" data-preview-seconds="10" data-describe="the opening title and the count of files">
  <div class="title" data-in="title" data-describe="the title, This is DeckTalk">This is DeckTalk</div>
</template>
```

```json
{ "id": "1.1:title", "phrase": "This is DeckTalk" }
```

No attribute on the page says when a cue fires. [Your first deck](https://docs.decktalk.ai/guides/first-deck#how-one-section-ties-four-files-together) writes one section across all four files, and [the page contract](https://docs.decktalk.ai/concepts/page-contract) lists every attribute.

### What a section can be

- A page of slides, where every reveal lands on its word: [Your first deck](https://docs.decktalk.ai/guides/first-deck).
- A conversation between voices, each turn its own take: [Write a dialogue](https://docs.decktalk.ai/guides/dialogue).
- Something that moves between two words, or a picture a program draws: [Things that move](https://docs.decktalk.ai/guides/motion).
- A video of your own, playing with its own sound: [Play a clip](https://docs.decktalk.ai/guides/clip-section).
- Any frame shape, wide, square or vertical: [Design a slide](https://docs.decktalk.ai/guides/design-a-slide).

[Examples](https://docs.decktalk.ai/examples) lists the finished projects `decktalk init --example` writes, such as a dialogue between two voices and a deck that moves.

### Using DeckTalk with an agent

`decktalk init` writes an `AGENTS.md` and a set of skills into the project. [Skills](https://docs.decktalk.ai/agents/skills) lists them and the folder each agent reads.

Open your agent in the project and paste this.

```text
Read AGENTS.md, then make a three-section lesson on binary search.
Rehearse with decktalk build --no-spend, show me the storyboard,
and ask me before any run that spends money.
```

`decktalk --help` and `decktalk schema` print the whole command line. Every command prints one JSON object under `--json`, and `--events` streams progress as JSON lines. [AGENTS.md](https://docs.decktalk.ai/agents/agents-md) names the calls an agent starts with, and the [CLI reference](https://docs.decktalk.ai/reference/cli#exit-codes) lists the exit codes.

Without a terminal, a build with something to buy refuses unless `--spend` or `--no-spend` is passed. An agent left alone cannot buy speech by accident. This is the whole answer from `decktalk --json build` in the starter with a voice named, which exits 2.

<!-- sample: build-json-no-terminal, decktalk --json build, on a fresh decktalk init my-lesson with [voices.narrator] id set and no API key, which exits 2 -->
```json
{
  "schema": 1,
  "ok": false,
  "findings": [],
  "error": {
    "code": "APPROVAL",
    "message": "This run costs $0.15 for 476 characters at $0.30 per 1,000 characters. No terminal is here to approve it.",
    "hint": "Run decktalk build --spend to approve that cost, or decktalk build --no-spend to play a placeholder wherever a take is missing and silence where a sound is unbought.",
    "location": null,
    "docs": "https://docs.decktalk.ai/reference/errors#APPROVAL"
  }
}
```

### Drive it from Python

The command line is the first client of a library. `decktalk.open` returns a `Project` with a method for each stage and for `build`, `check`, `status` and the other commands. Each method returns the same object its command prints, and nothing in the library prints.

```python
import decktalk

project = decktalk.open("my-lesson")
project.events.subscribe(lambda event: print(event.event, event.run))

result = project.build()
print(result.ok, result.film)
for finding in result.findings:
    print(finding.code.name, finding.message, finding.location.where)
```

A call that buys takes `spend=True` and `max_cost`. Without `spend=True` a call plays every take on disk and buys nothing. [The Python API](https://docs.decktalk.ai/reference/python-api) documents every call.

### What a build writes

A build writes its work under `build/`, and `decktalk status` reads it back. The film lands in `build/final/` with what goes with it.

```text
my-lesson.mp4              the film
my-lesson.srt              captions, as SubRip
my-lesson.vtt              captions, as WebVTT
my-lesson.chapters.txt     one chapter per section
my-lesson-transcript.html  a transcript page
my-lesson-poster.png       a poster frame
my-lesson.words.json       every word the film says, on the film's clock
my-lesson-captioned.mp4    the film with its captions drawn in, when [output] captioned asks
placements.json            where every section sits in the film
```

Voiced takes are kept in `takes/`, named by their digest. Commit that folder. Bought sounds and their ledger are kept in `score/`. [Build artifacts](https://docs.decktalk.ai/reference/artifacts) lists every path.

## How it is built

DeckTalk is a pipeline of six stages: `narrate`, `cue`, `record`, `score`, `assemble` and `verify`. Each stage is one command and one package. `decktalk build` runs them in order, or any span of them.

- **The words.** The voice returns a start and an end for every word. A cue names a spoken phrase. When a sentence is rewritten, every picture after it moves with the words.
- **The cache.** A take is named by a digest of what made it. Edit one sentence and only its turn is voiced again and its section recorded again.
- **Recording.** Headless Chromium records each page section against its word times, one frame at a time. ffmpeg cuts one mp4 with captions and chapters beside it.
- **Verify.** `decktalk verify` decodes the finished film and measures every start, cut, seam and landing.

[How it works](https://docs.decktalk.ai/concepts/how-it-works) walks the stages, and [ARCHITECTURE.md](https://github.com/jacobcbeaudin/decktalk/blob/main/ARCHITECTURE.md) explains each decision.

<!-- x-release-please-start-version -->

![The edit cycle. One sentence changes in script.md, and only its section is voiced and recorded again, while every other section comes back from the cache.](https://raw.githubusercontent.com/jacobcbeaudin/decktalk/v0.7.0-rc1/docs/images/edit-cycle-light.svg)

<!-- x-release-please-end -->

## What is measured

<!-- measured: generated by scripts/build_measured.py -->
- **Landing.** Every reveal of the starter landed within 49 ms of its word, against a limit of 80 ms plus half a frame, with a median of 25 ms over 36 reveals in 3 builds.
- **Builds.** A cold build of its 50.4 second film took 7.5 s, the same build with nothing changed 0.56 s, and the build after one changed word 4.3 s, recording 1 of 3 sections again.
- **Coverage.** The suites reach 98.3 percent of the package's statements.

Measured on macOS 26.6.2 arm64 (Apple M5 Pro) with DeckTalk 0.6.0rc1 and placeholder takes. [Every number and how it was measured](https://docs.decktalk.ai/reference/measured).
<!-- end measured -->

## Requirements and costs

- **Software.** DeckTalk runs on Linux, macOS and Windows with Python 3.12 or later. The first build downloads Chromium and ffmpeg.
- **Accounts.** A build that does not spend needs no account. A voiced build needs an ElevenLabs API key and a voice id, and DeckTalk never prints the key.
- **Cost.** Two things cost money: voiced narration, at your own ElevenLabs rate per character, and a generated score, priced per minute of audio. A turn whose text and voice have not changed is not voiced again.

[Requirements and costs](https://docs.decktalk.ai/requirements) lists every download and every command that costs money.

## Learn more

The docs are at [docs.decktalk.ai](https://docs.decktalk.ai), and agents can read them whole at [llms.txt](https://docs.decktalk.ai/llms.txt).

- [Cues](https://docs.decktalk.ai/concepts/cues) explains how a phrase becomes a second.
- [Sound](https://docs.decktalk.ai/concepts/sound) adds music, an ambience bed and effects on a cue.
- [The CLI reference](https://docs.decktalk.ai/reference/cli) lists every command and flag.
- [Configuration](https://docs.decktalk.ai/reference/configuration) lists every setting with its range and default.
- [Verify](https://docs.decktalk.ai/reference/verify) defines every measurement the finished film is judged by.
- [The FAQ](https://docs.decktalk.ai/help/faq#how-is-this-different-from-the-other-tools) compares DeckTalk with Remotion, Manim, Descript and Synthesia.

## Status and support

DeckTalk is alpha, and a minor release can still break things. One person maintains it. CI runs every check on Linux. The browser, media, end-to-end, platform and wheel checks run on macOS and Windows too. Every release is published from CI by trusted publishing, and every file on PyPI carries a provenance attestation.

- Report bugs and ask questions in [Issues](https://github.com/jacobcbeaudin/decktalk/issues).
- Report a vulnerability privately, as [SECURITY.md](https://github.com/jacobcbeaudin/decktalk/blob/main/SECURITY.md) explains.
- Read what changed in the [changelog](https://github.com/jacobcbeaudin/decktalk/blob/main/CHANGELOG.md).
- Work on DeckTalk itself by starting with [CONTRIBUTING.md](https://github.com/jacobcbeaudin/decktalk/blob/main/CONTRIBUTING.md).

DeckTalk is licensed under Apache-2.0 and made by [Jacob Beaudin](https://github.com/jacobcbeaudin).
