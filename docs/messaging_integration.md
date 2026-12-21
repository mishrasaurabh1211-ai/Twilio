# Haq Mera AI — Messaging Integration Guide

**Owner:** M4 — UX, Messaging, QA and Delivery
**Branch:** `m4/sms-integration`
**Status:** Standalone implementation tested (522 tests); end-to-end integration pending

**Updated:** 21 December 2026

---

## 1. Purpose

This document explains how to integrate the M4 messaging and spoken fallback modules with the M1 voice transport, M2 dialogue controller and M3 eligibility and knowledge modules.

The messaging module supports:

- Deterministic English, Hindi and Bengali SMS formatting.
- SMS encoding and segment estimation.
- Consent validation.
- Duplicate dispatch prevention.
- Twilio SMS submission.
- Message receipt storage.
- Delivery status retrieval.
- Multilingual spoken fallback.
- Application plan revision validation.
- Conservative handling of uncertain submission outcomes.

The messaging module does not independently manage voice calls, retrieve caller phone numbers, determine scheme eligibility or invoke an LLM.

## 2. Module Structure

```text
app/messaging/
├── __init__.py
├── formatter.py
├── segments.py
├── service.py
├── dispatcher.py
├── receipts.py
├── delivery.py
├── tracking.py
└── fallback.py
```

| Module | Responsibility |
|---|---|
| formatter.py | Format structured application plans as SMS text |
| segments.py | Estimate encoding units and SMS segments |
| service.py | Submit SMS requests to Twilio |
| dispatcher.py | Validate and execute consented SMS requests |
| receipts.py | Store message tracking identifiers |
| delivery.py | Retrieve and interpret provider delivery status |
| tracking.py | Connect stored receipts to delivery state updates |
| fallback.py | Generate multilingual status and spoken guidance |

## 3. Dependencies

The implementation uses the existing project dependencies:

- Python >= 3.11
- Pydantic >= 2.10, < 3
- Twilio == 9.10.9
- python-dotenv == 1.2.2
- pytest == 9.0.2 for testing

Install the project and development dependencies:

```cmd
python -m pip install -e ".[dev]"
```

Verify dependency consistency:

```cmd
python -m pip check
```

## 4. Environment Configuration

The messaging service uses the following environment variables:

```dotenv
TWILIO_ACCOUNT_SID=
TWILIO_AUTH_TOKEN=
TWILIO_PHONE_NUMBER=
```

For local manual testing only, a verified test recipient may be configured using:

```dotenv
TWILIO_TEST_RECIPIENT=
```

The test recipient variable must not be used as the destination for real callers.

Security requirements:

- Never commit `.env`.
- Never hardcode Twilio credentials.
- Never expose caller phone numbers to the LLM.
- Never include credentials or real phone numbers in test fixtures.
- Avoid logging SMS bodies containing personal information.
- Obtain recipient information from a trusted server-side source.

A shared Twilio project for voice and messaging is recommended, subject to team agreement and account eligibility.

### SMS budget and compact mode

The dispatcher requires a positive integer `max_segments` supplied by the integration layer. There is no approved production default or implemented SMS budget environment variable. The team must agree on the cap and configuration mechanism. Do not assume an example test cap is a production policy.

`allow_compact=False` is the default. Full formatting is attempted first. Only when the full message exceeds the cap and compact mode is explicitly enabled does the dispatcher try compact formatting. If neither permitted format fits, no SMS is submitted and spoken guidance is available. Compact mode can omit optional/conditional documents, so enabling it requires team approval and appropriate caller consent; a configuration flag alone is not consent.

## 5. Required Imports

```python
from app.contracts import (
    Language,
    ConsentState,
    SendState,
    SessionState,
    ActionPlanResult,
    SendPlanResult,
)

from app.messaging.service import TwilioSMSService
from app.messaging.receipts import SMSReceiptStore
from app.messaging.dispatcher import send_plan
from app.messaging.delivery import TwilioDeliveryTracker
from app.messaging.tracking import refresh_delivery_status

from app.messaging.fallback import (
    build_consent_response,
    build_dispatch_response,
    build_delivery_response,
    format_spoken_plan,
)
```

## 6. Service Initialization

Initialize messaging services during application startup when SMS functionality is enabled.

```python
sms_service = TwilioSMSService.from_env()

delivery_tracker = TwilioDeliveryTracker.from_env()

receipt_store = SMSReceiptStore()
```

The receipt store must be shared between dispatch and delivery tracking operations.

Do not create a separate receipt store for every request.

The current receipt store is in-memory and intended for a single-worker prototype. It does not provide persistence across application restarts or coordination between multiple processes.

Messaging initialization failures should not prevent the voice-only fallback from functioning.

## 7. Shared Session Contract

The messaging module uses the existing `SessionState` contract.

Relevant fields include:

```python
session.call_id
session.language
session.profile.revision
session.action_plan
session.recipient_verified
session.consent_state
session.consented_plan_revision
session.send_state
session.turn_id
```

The actual recipient phone number is supplied separately to the dispatcher.

The recipient must be securely associated with the current call and must not be generated by the LLM.

## 8. Consent Requirements

Before dispatching an SMS:

1. A valid application plan must exist.
2. The recipient must be verified.
3. The caller must explicitly grant SMS consent.
4. Consent must refer to the current application plan revision.
5. The SMS send state must permit a new dispatch.

The dispatcher independently validates these conditions.

The dialogue controller must invalidate consent and outdated plans when relevant caller information changes.

Declining SMS consent must not prevent the caller from receiving spoken application guidance.

## 9. Proposed Action Handling

The M2 dialogue controller returns a `TurnOutput` object.

When:

```python
turn_output.proposed_action == "send_sms"
```

the integration layer should evaluate and execute the proposed action.

Before executing it, verify:

- The conversation turn is still current.
- The profile revision is still current.
- The proposed plan revision matches the current action plan.
- Consent is valid.
- The recipient is verified.

The integration layer must not treat a proposed action as proof that an SMS has already been sent.

## 10. SMS Dispatch

The dispatcher is called using the following interface:

```python
result = send_plan(
    session,
    plan,
    recipient=verified_recipient,
    service=sms_service,
    max_segments=max_segments,
    receipt_store=receipt_store,
    allow_compact=False,
)
```

The integration layer must supply:

- The current `SessionState`.
- The current `ActionPlanResult`.
- A trusted and verified recipient.
- The initialized SMS service.
- A positive SMS segment limit.
- The shared receipt store.

The dispatcher performs:

1. Recipient and consent validation.
2. Application plan validation.
3. Duplicate dispatch checks.
4. Deterministic SMS formatting.
5. Segment limit checks.
6. Dispatch claiming.
7. Twilio submission.
8. Receipt storage.
9. Send-state updates.

The caller must serialize session access around dispatch operations.

The dispatcher is synchronous and performs network I/O. Integration into an asynchronous voice application must account for blocking operations, cancellation and session ownership.

## 11. Send State Interpretation

| Send state | Meaning |
|---|---|
| NOT_SENT | No dispatch has been claimed |
| CLAIMED | Dispatch claimed; submission may be in progress or uncertain |
| SENT | Provider accepted or submitted the message; delivery is not confirmed |
| DELIVERED | Provider reports successful delivery |
| FAILED | Submission or delivery failure has been established |

Typical transitions:

```text
NOT_SENT
    |
 CLAIMED
    |
    +------> SENT ------> DELIVERED
    |          |
    |          +--------> FAILED
    |
    +------> DELIVERED
    |
    +------> FAILED
```

An uncertain submission may remain in `CLAIMED`.

Do not automatically retry uncertain submissions. The provider may already have accepted the original request.

A failed status lookup does not establish delivery failure.

## 12. Dispatch Response Generation

Capture the expected revisions before starting the operation.

```python
expected_profile_revision = session.profile.revision
expected_plan_revision = plan.plan_revision
```

After dispatch, generate the spoken response:

```python
response = build_dispatch_response(
    session,
    result,
    expected_profile_revision=expected_profile_revision,
    expected_plan_revision=expected_plan_revision,
)
```

The response builder distinguishes:

- Successful submission.
- Confirmed delivery.
- Submission failure.
- Uncertain submission.
- Duplicate requests.
- Invalidated consent.
- Outdated application plans.

It includes spoken application guidance when appropriate.

The voice transport must independently recheck the current turn and revisions before playing the generated response.

## 13. Consent Response Generation

When the caller declines SMS or another consent-related response is required:

```python
response = build_consent_response(
    session,
    expected_profile_revision=expected_profile_revision,
    expected_plan_revision=expected_plan_revision,
)
```

A declined SMS request can be followed by the current spoken application plan.

An invalidated or outdated application plan must not be reused.

## 14. Delivery Tracking

Delivery status is retrieved using the shared receipt store.

```python
delivery_result = refresh_delivery_status(
    session,
    tracker=delivery_tracker,
    receipt_store=receipt_store,
)
```

The tracking module:

- Retrieves the stored message SID.
- Queries Twilio for the message status.
- Checks receipt consistency.
- Validates permitted send-state transitions.
- Updates the session when appropriate.
- Returns provider status and available delivery metadata.

The receipt store contains tracking identifiers, not SMS bodies or recipient phone numbers.

Receipt cleanup and retention must be coordinated with session lifecycle management.

## 15. Delivery Response Generation

```python
response = build_delivery_response(
    session,
    delivery_result,
    expected_profile_revision=expected_profile_revision,
    expected_plan_revision=expected_plan_revision,
)
```

The response must distinguish the following situations:

| Outcome | Caller-facing behaviour |
|---|---|
| Pending | Explain that delivery is not yet confirmed |
| Delivered | Confirm delivery |
| Failed | Explain failure and provide spoken fallback |
| Lookup failed | Explain that delivery could not be checked |
| Uncertain | Avoid promising successful delivery or automatic resend |
| Stale result | Suppress outdated application guidance |

Successful delivery announcements require matching plan revision information.

The integration layer must not fabricate a missing receipt revision.

## 16. Spoken Application Guidance

The spoken plan formatter can also be used independently:

```python
response = format_spoken_plan(
    plan,
    session.language,
)
```

Supported languages:

- English: `Language.EN`
- Hindi: `Language.HI`
- Bengali: `Language.BN`

The formatter includes available scheme names, recorded application status, deadlines, documents, website domains, offline procedures and disclaimers.

Closed or unknown application statuses, expired deadlines and invalid deadline formats do not produce active offline application instructions. Deadline checks use the India calendar date by default; the standalone formatter accepts an explicit `as_of` date for deterministic tests. Contradictory dispatch and delivery outcomes receive conservative spoken responses; invalidated consent suppresses stale success announcements.

Some dynamic document descriptions and procedures remain in English. Hindi and Bengali responses disclose this limitation.

The standalone formatter does not independently validate session revisions. Use the orchestration functions when responding to asynchronous SMS outcomes.

The dispatch and delivery response builders support:

```python
include_spoken_plan=True
```

This allows the caller to request spoken guidance even when SMS delivery succeeds, subject to revision validation.

## 17. Concurrency and Cancellation Requirements

The current messaging implementation requires cooperation from the integration layer.

M1 must ensure:

- Only one dispatch operation can claim a particular session at a time.
- Consent and plan revisions are checked immediately before dispatch.
- Session mutations are serialized.
- Provider operations do not block the voice event loop.
- Cancelling an asynchronous task is not assumed to cancel an already-running synchronous provider operation.
- Outdated responses are suppressed before playback.
- Delivery tracking does not overwrite unrelated or newer session information.

A Python thread may continue executing after its awaiting asynchronous task is cancelled.

Consequently, simply wrapping `send_plan()` or the dialogue controller in `asyncio.to_thread()` does not establish complete concurrency safety.

The exact session locking and worker strategy requires team agreement.

## 18. Integration Responsibilities

### M1 — Voice Transport

- Secure recipient retrieval and verification.
- Session lifecycle management.
- Execution of proposed SMS actions.
- Serialized session access.
- Non-blocking provider integration.
- Delivery tracking scheduling.
- Spoken response playback.
- Interruption and stale-response handling.
- Receipt cleanup.

### M2 — Dialogue Controller

- Explicit SMS consent.
- Consent-to-plan revision binding.
- Correct invalidation after profile changes.
- Appropriate proposed SMS actions.
- Avoid premature submission or delivery announcements.
- Support spoken guidance when SMS is declined or unavailable.

### M3 — Eligibility and Knowledge

- Verified scheme information.
- Accurate application availability and deadlines.
- Correct mandatory, optional and conditional documents.
- Official application links and offline procedures.
- Consistent structured application plans.
- Coordination on multilingual dynamic descriptions.

### M4 — Messaging and QA

- SMS formatting and segment estimation.
- Consent and dispatch validation.
- Provider submission and delivery tracking.
- Spoken fallback.
- Messaging integration documentation.
- Automated testing.
- Scheme verification support, subject to agreed ownership.
- End-to-end messaging and fallback QA.

## 19. Integration Branch Status

At the time of writing:

| Branch | Commit |
|---|---|
| origin/main | b81e9ca |
| Local m4/sms-integration | cacacec |
| origin/feat/wire-m2-controller | 0026988 |
| origin/fix/m2-controller-contracts | 36a55fc |

The corrected controller integration branch addresses controller initialization, typed session handling, reply chunk extraction and language synchronization.

However, it remains separate from main.

Execution of proposed SMS actions, secure recipient handoff and complete concurrency safety still require integration work.

The M4 fallback implementation and its tests are currently local, uncommitted changes.

## 20. Testing Baseline

| Test file | Passed |
|---|---:|
| test_sms_formatter.py | 65 |
| test_sms_segments.py | 47 |
| test_sms_service.py | 33 |
| test_sms_dispatcher.py | 57 |
| test_sms_receipts.py | 33 |
| test_sms_delivery.py | 52 |
| test_sms_tracking.py | 26 |
| test_sms_fallback.py | 160 |
| test_messaging_integration.py | 17 |
| **Total M4 tests** | **490** |
| Other team tests | 32 |
| **Total** | **522** |

```cmd
python -m pytest -q
```

Latest local result: `522 passed in 5.79s`. All 17 mocked messaging lifecycle tests and 160 fallback tests passed. No live SMS was sent by these tests. This baseline does not establish voice integration or production readiness.

Run dedicated integration tests with `python -m pytest tests/test_messaging_integration.py -q`.

## 21. Integration Acceptance Checklist

### Consent and Recipient Handling

- [ ] Recipient obtained from a trusted server-side source.
- [ ] Recipient verification completed.
- [ ] Phone numbers excluded from LLM context.
- [ ] Explicit SMS consent obtained.
- [ ] Consent bound to the current plan revision.
- [ ] Declined consent does not trigger SMS submission.
- [ ] Profile changes invalidate outdated consent and guidance.

### SMS Dispatch

- [ ] Proposed SMS action executes the dispatcher.
- [ ] Configurable segment limit enforced.
- [ ] Concurrent duplicate requests cannot trigger duplicate sends.
- [ ] Uncertain submissions do not automatically retry.
- [ ] Provider acceptance is not described as confirmed delivery.

### Delivery Tracking

- [ ] Shared receipt store used.
- [ ] Delivery status retrieved using the correct message SID.
- [ ] Terminal delivery states protected.
- [ ] Failed lookups distinguished from failed delivery.
- [ ] Receipt lifecycle and cleanup implemented.

### Spoken Fallback

- [ ] SMS refusal produces appropriate spoken guidance.
- [ ] SMS failure produces appropriate spoken guidance.
- [ ] Uncertain submission produces a conservative response.
- [ ] English, Hindi and Bengali responses played correctly.
- [ ] Outdated plans and responses suppressed.
- [ ] Caller can interrupt lengthy guidance.
- [ ] Native-language and pronunciation review completed.

### End-to-End QA

- [ ] Actual voice call tested.
- [ ] Consent-to-dispatch workflow tested.
- [ ] Duplicate request scenario tested.
- [ ] Profile correction during an operation tested.
- [ ] Voice interruption during an operation tested.
- [ ] Custom English SMS delivered.
- [ ] Custom Hindi SMS delivered.
- [ ] Custom Bengali SMS delivered.
- [ ] Official URL delivery tested.
- [ ] Government scheme information verified.
- [x] Complete local regression suite passed (522 tests; rerun after integration).

## 22. Known Limitations

1. The Twilio trial account supports predefined SMS templates only in the observed tests. Live custom multilingual messages remain untested.

2. Production India SMS routing, sender eligibility and applicable registration requirements require confirmation before deployment.

3. SMS segment estimation preserves individual multi-unit characters at multipart boundaries but is not a guarantee of provider billing or grapheme-cluster preservation.

4. Hindi and Bengali static labels are translated, but dynamic scheme information may remain in English.

5. Native-language review and actual text-to-speech pronunciation testing remain pending.

6. Receipt storage is in-memory and is not suitable for durable multi-worker operation without additional infrastructure.

7. Complete concurrency safety depends on integration-layer session management.

8. The action plan contract does not independently establish that every included scheme has been officially verified.

9. Application status and deadline safeguards are implemented; source accuracy and current availability still require verification.

10. Compact mode may omit optional or conditional documents; keep disabled until policy and consent are agreed.

11. Actual end-to-end voice and SMS integration has not yet been completed.

12. A successful standalone test suite does not establish production readiness.

## 23. Pending Team Decisions

The following proposals require team confirmation:

- Shared Twilio account and upgrade responsibility.
- Permitted India SMS routing and sender registration.
- Secure recipient handoff mechanism.
- Session locking and cancellation strategy.
- Maximum permitted SMS segments.
- Full versus compact SMS formatting.
- Delivery polling schedule or authenticated callbacks.
- Receipt retention and cleanup policy.
- Scheme verification ownership.
- Native-language review ownership.
- Integration branch merge order.
- Pull request review and approval process.

## 24. Conclusion

The M4 messaging and spoken fallback modules are implemented and have passed the current standalone automated tests.

The next objective is final review and PR, integration with M1 and M2, scheme verification with M3 and end-to-end QA. The scheme audit is deferred, not completed.

The system must communicate SMS submission, delivery, failure and uncertainty accurately while ensuring that callers can still receive useful spoken guidance when SMS is unavailable.

Haq Mera AI provides preliminary guidance and must not represent itself as an official government approval service.
