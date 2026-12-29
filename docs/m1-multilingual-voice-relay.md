# M1 multilingual voice relay and live-call diagnostics

## Live-call finding

On Dec 27, 2026, a real incoming call connected to the signed webhook and
WebSocket. Agent text was generated, but Twilio reported 64106 because the
default greeting was configured for `en-US`, while M2 sent `en-IN` tokens.
Matching the local default locale and Google voice to `en-IN` restored audible
English for the first two turns. A later third live turn was silent. All three
questions produced text in a local signed WebSocket replay, so the cause of
the intermittent live silence is not yet proven.

This patch preserves the initial locale/provider/voice, registers the other
M2 output locales with their matching Google Chirp3-HD voices, and explicitly
allows prompts during agent speech. Existing barge-in cancellation remains
enabled. When the agent changes the primary language, it sends a ConversationRelay
`language` message before its first reply token to request corresponding TTS
and STT. The per-token `lang` still selects the reply voice. An English accent
change alone does not change the caller's recognition language.

Reference: [ConversationRelay TwiML](https://www.twilio.com/docs/voice/twiml/connect/conversationrelay),
[WebSocket messages](https://www.twilio.com/docs/voice/conversationrelay/websocket-messages),
[supported TTS voices](https://www.twilio.com/docs/voice/twiml/say/text-speech).

## Test and retest locally

Local `.env` (do not disclose existing Twilio credentials):

```env
TWILIO_LANGUAGE=en-IN
TWILIO_TTS_PROVIDER=Google
TWILIO_TRANSCRIPTION_PROVIDER=Google
TWILIO_VOICE=en-IN-Chirp3-HD-Aoede
USE_M2_AGENT=true
TWILIO_VALIDATE_SIGNATURES=true
```

Use the active public HTTPS URL and signed inbound webhook for live testing.
Run `python -m pytest -q` before restarting Uvicorn. These automated tests
validate the XML and WebSocket messages, not actual telephony speech, language
recognition, or translated reply quality. The current MockLLMProvider and
unverified scheme rules remain unchanged; do not use real citizen profiles.

Test three consecutive English turns, then request Bengali and ask a Bengali
question; repeat for Hindi and return to English. Allow the agent to finish a
reply before testing a deliberate interruption. Confirm audible replies, correct
language, continued conversation after interruption, and `active_sessions: 0`
after hang-up. Set appropriate Twilio call duration and spending limits.

## Diagnostic log interpretation

* `prompt_completed`: a complete STT prompt arrived (logs only character count).
* `reply_started` / `reply_sent`: text is being sent / final text event was sent;
  these do not certify that the caller heard the speech.
* `call_interrupted generation_active=...` / `reply_cancelled`: distinguish
  interruption of audio already playing from cancellation of active generation.
* `language_switch_requested`: backend requested the specified locale; actual
  provider language switching still needs verification in live calls.
* `relay_error code=...`: Twilio error number only; no returned speech tokens or
  raw description are written to logs.

The initial public-call 64106 issue is addressed by configuring each locale.
Intermittent live silence and M2/M3 answer relevance remain separate test items.
