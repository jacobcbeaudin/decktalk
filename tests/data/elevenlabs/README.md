# Recorded ElevenLabs replies

These are reply bodies the ElevenLabs API really sent, kept byte for byte, each beside the request
that bought it. `tests/contract/test_recorded_replies.py` runs the real adapters over them, so a
rule that holds for a reply written by hand and fails for a real one is caught without a key.

They were captured on 2026-12-06 with `output_format=mp3_44100_128`. The speech replies came from
`POST /v1/text-to-speech/{voice}/with-timestamps` on the model `eleven_multilingual_v2`. The sound
reply came from `POST /v1/sound-generation` on the model `eleven_text_to_sound_v2`.

| File | Text | Why it is here |
|---|---|---|
| `speech-92016-01` | `Yes.` | The shortest take, one word long. |
| `speech-91662-01` | `Yes.` and a sentence of 275 characters | Two paragraphs in one request, and a long take. |
| `speech-91662-02` | `The total comes to 42.` | A take that ends on a number. |
| `speech-91662-03` | `If x < 10, we stop. Otherwise we carry on.` | A bracket the script wrote, which is no markup. |
| `speech-92016-03` | `Please press the button and then stop.` | A take that ends on a plosive. |
| `speech-92016-04` | `He filled the glass.` | A take that ends on a sibilant. |
| `speech-91662-05` | `Do you see what changed?` | A take that ends on a question mark. |
| `speech-92016-06` | Two sentences with a pause of 1.5 seconds between them | A timed pause, sent as a break tag. |
| `sound-sound-generation-94560-02` | A half second interface click | The one sound reply, which is raw mp3. |

Each `NAME.reply.json` or `NAME.reply.mp3` is the response body and nothing else. Each
`NAME.request.json` records the method, the endpoint, the query and the JSON body that were sent,
and the names of the headers. No file holds a key or a header value. The voice id in every endpoint
is replaced by `VOICE_ID`, and the `voice` field says whether the voice was a premade one or one
from the account's own library.

## Refreshing them

Refreshing spends money, about 500 characters of speech and one half second effect. No check does
it, so a person does it by hand, with a key of their own.

1. For each `NAME.request.json`, send its `request_body` as JSON with its `method` to
   `https://api.elevenlabs.io` followed by its `endpoint`, a question mark and its `query`. Put a
   voice id in place of `VOICE_ID`, and send the key in the `xi-api-key` header.
2. Write the response body, unchanged, over `NAME.reply.json` or `NAME.reply.mp3`.
3. Update the date and the model ids above if they moved.
4. Run `uv run pytest -q tests/contract/test_recorded_replies.py` and then the same with `-m media`.

A new take is a new reading, so its times differ from these. A test that fails after a refresh
says something the service does has changed, and the test is the place to read what.
