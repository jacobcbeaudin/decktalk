# Security

## How DeckTalk handles your API key

DeckTalk reads the ElevenLabs API key from the environment or from `.env` in the project directory.

- DeckTalk never prints the key.
- DeckTalk never writes the key under `build/`.
- DeckTalk sends the key only to the ElevenLabs base URL this machine sets
  (`[elevenlabs] base_url`). No project file can set it.
- The voice id is not a secret.
  [What a voiced run needs](https://docs.decktalk.ai/requirements#what-a-voiced-run-needs) says
  where it is set.

## A project's programs can read your key

A render section names a program in `render_command`. The program runs with your user's rights and
can read every file you can, including the `.env` with your key. DeckTalk refuses a project's
programs by default. Read them before you allow them with this machine's `record.programs` key.
[Programs a project names](https://docs.decktalk.ai/reference/trust#programs-a-project-names) has
the detail.

## A project's pages run in a browser with your network

A deck is HTML and JavaScript, and DeckTalk opens it in headless Chromium. By default Chromium runs
without its sandbox, and the page can reach anything this machine can. Before you open a project
someone else wrote, set `record.page_policy = "untrusted"` in this machine's file.
[A page someone else wrote](https://docs.decktalk.ai/reference/trust#a-page-someone-else-wrote) says
what that setting does.

## Verify a release

CI publishes every release by [trusted publishing](https://docs.pypi.org/trusted-publishers/), and
every file on PyPI has a [provenance attestation](https://docs.pypi.org/attestations/). The
attestation names the repository and the workflow that built the file, and Sigstore signs it. The
`pypi-attestations` tool downloads one file and its attestation from PyPI and checks both against
this repository:

```console
uvx pypi-attestations verify pypi --repository https://github.com/jacobcbeaudin/decktalk pypi:decktalk-0.5.0-py3-none-any.whl
```

It prints `OK:` and the file name when `release.yml` built the file from this repository. It exits
1 when the file was built anywhere else, or when the file does not match its attestation. Any file
name from the release's page on PyPI works after `pypi:`.

## Supported versions

Only the latest release receives security fixes while DeckTalk is alpha. A fix ships in the next
release, and its advisory names that version.

## Report a vulnerability

Report a vulnerability through
[GitHub's private vulnerability reporting](https://github.com/jacobcbeaudin/decktalk/security/advisories/new).
Do not open a public issue. Expect a reply within a week.
