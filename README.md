# Haq Mera AI

Haq Mera AI is a voice-first, multilingual guide for discovering public schemes, checking preliminary eligibility, and explaining verified next steps. It is an independent guidance service, not a government authority.

This repository currently combines:

- M1: Twilio ConversationRelay transport, call lifecycle, cancellation, signature checks, and deployment readiness.
- M3: deterministic scheme registry, search, tri-state eligibility evaluation, and action planning.
- M2: the agent/controller work is developed on `feat/agent` and connects through the `TurnService` boundary in `app/turns.py`.

## Local setup

```bash
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
cp .env.example .env       # Windows PowerShell: Copy-Item .env.example .env
python -m pytest -q
python -m uvicorn app.main:app --reload
```

Do not commit `.env` or share Twilio tokens in chat, screenshots, issues, or pull requests.

## Voice endpoints

| Endpoint | Purpose |
| --- | --- |
| `POST /voice/inbound` | Validated Twilio webhook returning ConversationRelay TwiML |
| `WS /voice/relay` | Relay setup, prompt, interrupt, and error event loop |
| `GET /health` | Process liveness |
| `GET /ready` | Safe configuration readiness report |

The voice transport starts with `EchoTurnService` so the team can prove the phone-to-WebSocket path before coupling it to the conversational controller.

## First real-call test

1. Deploy this service or expose port 8000 through an HTTPS tunnel.
2. Set `PUBLIC_BASE_URL` to that exact public HTTPS origin.
3. Store `TWILIO_AUTH_TOKEN` in the local/deployment secret manager and keep signature validation enabled.
4. Configure the Twilio number's incoming voice webhook as `POST https://YOUR_HOST/voice/inbound`.
5. Call the number and confirm the greeting and echo response.
6. Interrupt a response and confirm no stale response continues.

## M1-to-M2 handoff

Implement the `TurnService` protocol in `app/turns.py` and inject it with `create_app(turn_service=...)`. The transport cancels the active service task on an interruption or a newer completed prompt. Implementations must therefore be cancellation-safe and should keep irreversible actions behind validated, idempotent tool boundaries.

## Production checks

- Keep `TWILIO_VALIDATE_SIGNATURES=true`.
- Use the exact externally visible HTTPS origin in `PUBLIC_BASE_URL`.
- Test each language, transcription provider, TTS provider, and voice combination on a real call.
- Keep recording and transcript logging disabled unless informed consent and retention controls are implemented.
- Set Twilio budget alerts and a maximum call duration.
