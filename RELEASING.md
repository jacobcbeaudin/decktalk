# Releasing

How CI judges a change, and how a judged change becomes a release. [CONTRIBUTING.md](CONTRIBUTING.md)
covers setup, the checks and the commit rules.

## What CI runs

`.github/workflows/ci.yml` is the only workflow that runs a check. A `plan` job runs
`scripts/check.py --json --when <moment>`, and a `run` job takes its runner, its timeout and its one
command from each row. A generated matrix cannot be a required check, because a ruleset names a
check by literal string, so the workflow ends with a static job named `ci` that aggregates every leg.
**`ci` is the one required check on `main`**, and nothing pushes to `main` except a pull request it
judged.

`.github/workflows/release.yml` never runs a check. It starts from a completed run of `ci` and
releases only when that run was a green push on `main`, so what ships is what `ci` judged. The tag
goes on the merge commit of the release pull request, so only the `ci` run of that commit creates
it. A run for any other commit keeps the release pull request up to date and tags nothing.

PyPI is the one place a release goes. The `wheel` row of `scripts/check.py`, which every pull
request runs, builds the wheel and the sdist from the tag and installs the wheel on its own. The
upload uses trusted publishing, so no PyPI token is stored anywhere, and it passes over a file
that already arrived. The files are attached to the GitHub release after the upload.

## One-time setup

- On PyPI, under your account, Publishing, add a pending publisher: project `decktalk`, owner
  `jacobcbeaudin`, repository `decktalk`, workflow `release.yml`, environment `pypi`.
- On GitHub, under Settings, Environments, make the environment `pypi` with Jacob Beaudin as its
  required reviewer, because a PyPI version can never be uploaded again.
- On GitHub, under Settings, Actions, General, Workflow permissions, allow GitHub Actions to create
  and approve pull requests.
- On GitHub, under Settings, Secrets and variables, Actions, add the secret `ELEVENLABS_API_KEY` and
  the variable `ELEVENLABS_VOICE_ID`. Only the weekly `live` row reads them, and without them its
  test skips.

Every action is pinned to a commit SHA with its version in a comment, every workflow grants
`contents: read` at the top and more only per job, and the `zizmor` hook, at the version uv.lock
pins, audits every workflow and the local action at every commit and in the `lint` group. The name
`release.yml` and the environment name `pypi` are registered with the trusted publisher, so neither
may be renamed.

Two rows gate no pull request and no push, and run weekly or when a manual run of `ci.yml` chooses
the `schedule` moment. `scaffold` records every packaged project several times over. `live` buys one
sentence from the real ElevenLabs API and builds a film from it, which is the one check that would
notice the service changing what it sends. It is the only step handed the key, and the step names
the two events it may run on, so no pull request can reach it.

Every leg holds a reveal to its own frame, the hosted macOS and Windows rows and the weekly
`scaffold` row as much as the Linux ones, because the recorder steps the section clock and a slower
runner records the same frames. `tests/support/timing_policy.py` holds that rule and the time budgets.

Coverage has one floor, measured on Linux and written by `uv run python scripts/check_coverage.py --write`
rather than typed. The record only rises, and a run is held to it less a point of margin. Every
suite that measures has to leave a data file with something in it, so a leg that never ran fails by
name.

## How the version moves

release-please keeps a release pull request open against `main`. It bumps the version in
`pyproject.toml`, `src/decktalk/runtime/src/index.ts` and the pinned blocks of `README.md`,
writes `CHANGELOG.md`, and
picks the bump from the commits since the last release. That pull request runs `ci` like any other,
and a job in `ci.yml` runs `scripts/check.py --group generated --write` on its branch and
commits every file that changed, so no bot ever writes to `main`. The `rehearsal` group runs the same
release path on every pull request first, and the docstring of `scripts/rehearse_release.py` says
what it bumps and what it refuses.

| Commit | Bump while the version is below 1.0 | Bump from 1.0 |
|---|---|---|
| `fix:` | patch | patch |
| `feat:` | minor | minor |
| A `BREAKING CHANGE:` footer | minor, because `bump-minor-pre-major` is set | major |

The wheel is `src/decktalk` alone, so `exclude-paths` in `release-please-config.json` lists `docs`,
`assets`, `scripts`, `site`, `tests` and `.github`, and a commit confined to those bumps nothing. The option
matches directory prefixes only, so a commit that edits a root file such as `README.md` counts in
full under its own type.

## Candidates and finals

Every release is a candidate until a person names the final one. The package in
`release-please-config.json` stays in the series for good, with `"versioning": "prerelease"`,
`"prerelease-type": "rc1"` and `"prerelease": true`, and nobody edits those settings to release.

| On `main` since the last release | release-please proposes |
|---|---|
| Any fix, feature or breaking change after `0.5.0-rc2` | `0.5.0-rc3` |
| A commit with a `Release-As: 0.5.0` footer | `0.5.0` |
| A feature after the final `0.5.0` | `0.6.0-rc1` |
| A fix after the final `0.5.0` | `0.5.1-rc1` |
| A feature after `0.5.1-rc1` | `0.6.0-rc1` |
| Only hidden types, such as `docs:` or `chore:` | nothing |

`tests/scripts/next_version.test.mjs` runs each row through release-please's own code.

A final release is one pull request. Its commit carries a `Release-As: 0.5.0` footer as the last line
of the message and changes a file outside every entry of `exclude-paths`, such as `README.md`. On
merge, the release workflow marks it the latest release and replaces its notes with the notes of the
whole series from `scripts/release_notes.py`.

The tag is semver and the package is PEP 440, so the tag is `v0.5.0-rc2`, the wheel is
`decktalk-0.5.0rc2-py3-none-any.whl` and its metadata says `0.5.0rc2`. uv.lock records the version
of the package itself, so it is one of the `extra-files` the bump writes, and uv reads either
spelling there.
`tests/contract/test_release_versions.py` accepts both spellings as long as every file names one
version. uv and pip pass over a candidate unless it is named, so to install one, name it:
`uv tool install decktalk==0.5.0rc2`.

## To release

1. Merge the release pull request. release-please creates the tag and the GitHub release.
2. Wait for the release workflow. It builds the wheel and the sdist from the tag with the `wheel`
   row and checks that the tag and the packaged version agree.
3. Approve the `pypi` environment, then check PyPI. A PyPI version can never be uploaded again.
4. The workflow attaches the wheel and the sdist to the GitHub release.

If another commit reached `main` before the `ci` run of the release commit ended, that run was
cancelled and no run tags the release. Run the cancelled `ci` run of the release commit again, and
the release follows when it is green.

If a job fails after the tag exists, fix the cause and use **Re-run failed jobs** on the release
run. It runs the failed job and every job after it again, with the files the run already built,
and asks for the approval again. The upload passes over a file that already arrived, so a run
again after a partial upload completes it. Never use **Re-run all jobs**: it starts again at
release-please, which finds the release it already made, so every later job is skipped, the run is
green and nothing is uploaded.
