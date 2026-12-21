# Haq Mera AI – SMS Feasibility and Implementation Report

**Owner:** M4 – Messaging, UX and QA

**Initial testing date:** 19 December 2026

**Last updated:** 21 December 2026

**Branch:** `m4/sms-integration`

**Status:** Standalone messaging and spoken fallback implemented and tested; live custom SMS and team integration pending.

---

## 1. Objective

Evaluate the feasibility of using Twilio to deliver personalized, multilingual government scheme guidance through SMS to Indian mobile numbers.

The messaging component is intended to provide citizens with:

- Potentially eligible government schemes.
- Application status and deadlines.
- Required and optional documents.
- Official application links.
- Offline application procedures.
- Preliminary eligibility disclaimers.

The component must enforce recipient verification, explicit consent, duplicate-send protection and accurate delivery-status reporting.

## 2. Development and Testing Environment

| Component | Details |
|---|---|
| Account type | Twilio Trial |
| Recipient country | India (+91) |
| Configured sender | Assigned Twilio trial number (+1) |
| Operating system | Windows |
| Python | 3.14.2 |
| Virtual environment | `.venv` |
| Twilio SDK | 9.10.9 |
| python-dotenv | 1.2.2 |
| Pydantic | 2.14.4 |
| pytest | 9.0.2 |
| Development branch | `m4/sms-integration` |

Initial feasibility testing used Twilio SDK 9.14.1 and python-dotenv 1.2.4. These were subsequently changed to align with the dependency versions specified by M1.

API authentication and delivery-status retrieval were successfully revalidated after the dependency changes.

## 3. Initial SMS Feasibility Results

| Test | Result |
|---|---|
| SMS through Twilio Console | Passed |
| Environment variable loading | Passed |
| API authentication | Passed |
| Automatic sender selection | Failed – 572003 |
| Explicit sender selection | Passed |
| Predefined SMS template | Passed |
| Physical SMS receipt | Passed |
| API delivery confirmation | Passed |
| SMS segment retrieval | Passed |
| Custom English SMS | Blocked – 572006 |
| Custom Bengali SMS | Deferred |
| Custom Hindi SMS | Deferred |
| Official government URL delivery | Not verified |
| Actual messaging cost | Not verified |

## 4. Successful Live SMS Delivery

A predefined appointment reminder message was successfully sent using the Python Twilio SDK.

- Template identifier: `sms_appointment_reminders`
- Initial API status: `queued`
- Final API status: `delivered`
- Physical receipt: Confirmed
- Number of segments: 1
- Error code: None
- Price: Not reported by API
- Date: 19 December 2026
- Time sent: 21:28:14 IST

Both physical receipt and programmatic delivery confirmation were verified.

This establishes that the tested trial account can deliver a predefined SMS to the verified Indian recipient. It does not establish unrestricted custom messaging capability.

## 5. Errors Encountered

### 5.1 Error 572003 – Sender Selection

The initial API request omitted the sender number.

Twilio rejected the request because the sender was not assigned to the verified messaging recipient.

**Resolution:** Explicitly specify the assigned Twilio number using the `from_` parameter.

### 5.2 Error 572006 – Custom Message Restriction

The custom English SMS request was rejected because the trial account only supports predefined SMS templates.

**Resolution:** Live custom message testing requires an account configuration that supports custom messaging.

This restriction prevents meaningful live testing of personalized English, Bengali and Hindi SMS messages using the current trial account.

## 6. India-Specific Messaging Considerations

- SMS delivery to a verified Indian mobile number has been demonstrated.
- A US Twilio number was used as the configured sender.
- A different numeric sender identifier appeared on the recipient's mobile phone.
- This observation is consistent with international routing but does not independently establish routing classification or regulatory eligibility.
- Domestic routing, international routing, sender eligibility, DLT registration and template requirements must be confirmed for the intended deployment.
- The trial account did not permit independent management of geographic messaging permissions.
- Official government URL delivery remains unverified.
- Upgrading the account alone does not guarantee successful custom SMS delivery to India.
- Production pricing and actual messaging costs remain unverified.

No account upgrade has been performed as part of this implementation.

## 7. Messaging Architecture

The messaging implementation is located under `app/messaging/`.

| Module | Responsibility |
|---|---|
| `__init__.py` | Package initialization |
| `formatter.py` | Deterministic multilingual SMS formatting |
| `segments.py` | SMS encoding and segment estimation |
| `service.py` | Twilio SMS submission |
| `dispatcher.py` | Consent validation, dispatch claiming and orchestration |
| `receipts.py` | Message SID retention and receipt lookup |
| `delivery.py` | Provider status retrieval and state transitions |
| `tracking.py` | Session-level delivery tracking |
| `fallback.py` | Multilingual spoken status and application guidance |

### 7.1 Processing Workflow

1. Receive an `ActionPlanResult` from the agent.
2. Validate recipient verification and explicit consent.
3. Confirm that the consented plan revision matches the current action plan.
4. Format the application plan in the selected language.
5. Estimate SMS encoding units and segment count.
6. Enforce the configured segment limit.
7. Claim the dispatch operation.
8. Submit the message through Twilio.
9. Retain the returned Message SID when available and valid.
10. Retrieve and interpret the delivery status.
11. Update the session state.
12. Communicate the actual outcome through the voice layer once integrated.

The implementation reuses the existing shared contracts in `app/contracts.py`.

No independent changes to the shared contracts were required.

## 8. Multilingual SMS Formatting

The formatter supports:

| Language | Language code |
|---|---|
| English | `en-IN` |
| Hindi | `hi-IN` |
| Bengali | `bn-IN` |

The formatter includes scheme names, application status, deadlines, documents, application links, offline procedures and preliminary eligibility disclaimers.

Formatting is deterministic and does not require an LLM.

Localized scheme names are selected when available, with fallback to the English name and then the scheme identifier.

Static labels, application statuses and the standard disclaimer are localized.

### Current limitations

- Dynamic document names and offline procedures are preserved from the source data and are not automatically translated.
- Regional-language wording requires linguistic review.
- Live multilingual SMS delivery has not been verified.
- Closed, unknown, expired and invalid deadline conditions suppress active offline instructions; recorded information remains available for reference.
- Compact formatting is implemented but disabled by default; it can omit optional documents and requires team approval and appropriate caller consent.

## 9. SMS Encoding and Segment Estimation

The segment estimator supports GSM-7 and Unicode messages.

| Encoding | Single segment | Multipart segment capacity |
|---|---:|---:|
| GSM-7 | 160 units | 153 units |
| Unicode | 70 units | 67 units |

The estimator accounts for GSM-7 extension characters and UTF-16 encoding units.

The dispatcher and messaging service enforce a configurable maximum estimated segment count before submission.

A sample application plan produced the following estimates:

| Language | Encoding | Characters | Estimated segments |
|---|---|---:|---:|
| English | GSM-7 | 399 | 3 |
| Hindi | Unicode | 393 | 6 |
| Bengali | Unicode | 369 | 6 |

These results apply only to the tested sample plan.

### Current limitations

- Segment estimates are not guaranteed to match every provider-specific encoding or segmentation behavior.
- Multipart estimation preserves individual multi-unit characters at boundaries; grapheme clusters and provider-specific behavior are not guaranteed.
- Actual messaging costs have not been established.
- Compact formatting may reduce segment counts but does not guarantee savings.

## 10. Twilio Messaging Service

The reusable `TwilioSMSService` supports:

- Environment-based configuration.
- Injectable Twilio clients for testing.
- E.164-style recipient format validation.
- Empty-message rejection.
- Configurable estimated segment limits.
- Explicit sender selection.
- Twilio API error handling.
- Network error handling.
- Distinction between confirmed rejection and uncertain submission.

A syntactically valid phone number is not necessarily an authorized or verified recipient.

The production integration must securely supply the actual verified recipient number.

An uncertain submission is not automatically retried because Twilio may already have accepted the original request.

## 11. Consent and Duplicate Dispatch Protection

The dispatcher validates:

- Recipient verification.
- Explicit consent.
- Availability of the current action plan.
- Equality between the requested and current action plans.
- Matching consented plan revision.
- Successful action plan generation.
- Availability of actionable schemes.
- Current SMS send state.
- Absence of an existing receipt for the call.

The implementation uses the shared `ConsentState`, `SendState`, `SessionState` and `SendPlanResult` contracts.

### 11.1 Send State Transitions

| Current state | Permitted next states |
|---|---|
| `NOT_SENT` | `CLAIMED` |
| `CLAIMED` | `SENT`, `DELIVERED`, `FAILED` |
| `SENT` | `DELIVERED`, `FAILED` |
| `DELIVERED` | No different state |
| `FAILED` | No different state |

Repeated updates to the same state are permitted.

An uncertain submission remains in the `CLAIMED` state to prevent an unsafe automatic retry.

The dispatcher currently follows a conservative one-dispatch-per-call policy.

### Current limitations

- The caller must serialize dispatch with other updates to the same session.
- Cross-worker and restart-safe idempotency are not implemented.
- Secure recipient binding requires coordination with M1.
- Stale turn and profile revision checks must be enforced by the integration layer.
- Unexpected exceptions and uncertain submission recovery require additional hardening.

## 12. SMS Receipt Storage

The `SMSReceiptStore` retains:

- Call identifier.
- Action plan revision.
- Twilio Message SID.
- Receipt creation timestamp.

The store provides:

- Lookup by call identifier.
- Lookup by Message SID.
- Duplicate receipt protection.
- Conflicting receipt rejection.
- Explicit removal.
- TTL-based pruning.
- Thread-safe individual storage operations.

Recipient phone numbers and SMS message bodies are not stored in receipt objects.

### Current limitations

The receipt store is in-memory and does not survive application restarts.

Automatic cleanup scheduling, retention policy, shared application lifecycle management and cross-worker persistence remain pending.

Thread-safe storage operations do not establish atomicity across the entire dispatch and delivery workflow.

## 13. Delivery Status Handling

The `TwilioDeliveryTracker` retrieves message status using the Message SID.

| Twilio status | Internal send state |
|---|---|
| `accepted` | `SENT` |
| `scheduled` | `SENT` |
| `queued` | `SENT` |
| `sending` | `SENT` |
| `sent` | `SENT` |
| `delivered` | `DELIVERED` |
| `undelivered` | `FAILED` |
| `failed` | `FAILED` |
| `canceled` | `FAILED` |

The internal `SENT` state represents provider submission or processing, not necessarily confirmed carrier delivery.

The tracking workflow validates receipt association, rejects mismatched Message SIDs, handles unknown provider statuses and prevents invalid backward state transitions.

Delivery metadata may include:

- Provider status.
- Provider error code.
- Number of segments.
- Price.
- Price currency.
- Original action plan revision.

API acceptance must never be presented as confirmed delivery.

A failed status lookup must not automatically be interpreted as failed SMS delivery.

## 14. Automated Testing Results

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

## 15. Live Delivery Tracking Verification

The newly implemented receipt and delivery tracking components were verified against the actual Twilio API using a previously delivered trial SMS.

No additional SMS was submitted.

A synthetic local session and receipt association were created for this read-only verification.

| Verification item | Result |
|---|---|
| Twilio authentication | Successful |
| Message SID lookup | Successful |
| Status retrieval | Successful |
| Provider status | `delivered` |
| Initial session state | `SENT` |
| Final session state | `DELIVERED` |
| Session updated | True |
| Provider error code | None |
| Number of segments | 1 |
| Price | Not reported |
| Price currency | Not reported |

The live verification confirms that the implemented tracker can retrieve real Twilio delivery information and update the corresponding local session.

It does not establish live custom SMS submission, automatic polling or end-to-end voice integration.

## 16. Security and Privacy

The implementation follows these requirements:

- Credentials are stored in the local `.env` file.
- `.env` and `.venv` are excluded from Git tracking.
- Actual credentials, personal phone numbers and live Message SIDs must not be committed.
- Recipient phone numbers must not be passed to the LLM.
- SMS dispatch requires recipient verification and explicit consent.
- Consent must correspond to the current action plan revision.
- Duplicate SMS dispatch must be prevented.
- Uncertain submissions must not be automatically retried.
- Synthetic phone numbers used in automated tests must remain restricted to mocked operations.
- Provider errors must not unnecessarily expose sensitive information.

A preliminary pattern-based security scan was performed. The flagged values were identified as synthetic test phone numbers.

This scan is not a comprehensive security audit.

## 17. Spoken Fallback

Implemented deterministic English, Hindi and Bengali status messages, spoken plan formatting and revision-aware response builders. Declined consent, submission failure, uncertain submission and failed delivery or lookup can produce spoken guidance without another SMS. Contradictory results and invalidated consent must not produce success announcements. Closed, unknown, expired and invalid deadline conditions suppress active offline instructions. Website domains are read for reference, not independently verified. Native-language review, TTS and interruption testing remain pending.

## 18. Team Integration Requirements

The following items require coordination with M1 and M2:

- Shared Twilio account and configuration.
- Secure recipient-number handoff.
- Binding recipient verification to the actual destination number.
- Invocation of the SMS dispatcher when M2 proposes `send_sms`.
- Validation of current turn, profile revision and action plan revision.
- Session-level concurrency and interruption protection.
- Correct extraction of spoken response chunks.
- Accurate SMS outcome announcements.
- Shared receipt-store lifecycle and cleanup.
- Delivery polling or authenticated status callbacks.
- Spoken fallback integration.

#### 18.1 Integration Branch Observations

Historical inspection of `feat/wire-m2-controller` found controller initialization, typed session and chunk extraction issues. The inspected `fix/m2-controller-contracts` branch (36a55fc) addresses these, but proposed SMS action execution, trusted recipient binding and cancellation safety remain pending. These are source-inspection findings, not a fresh remote branch check. M4 has not modified teammate-owned integration files.

## 19. Implementation Status

Standalone messaging, spoken fallback, compact formatting, deadline safeguards and segment boundary handling are implemented and tested. The local branch was merged with the inspected main snapshot b81e9ca and team dependencies installed. The latest baseline is 522 passing tests. Predefined trial SMS delivery and read-only delivery tracking were verified live. Custom multilingual SMS, official URL delivery, costs, production routing and voice integration remain unverified.

## 20. Remaining Tasks

- Final regression and security review, commit, push and PR.
- Coordinate trusted recipient binding, consent invalidation, serialized dispatch, delivery tracking and voice playback with M1/M2.
- Agree segment budget and compact consent policy; keep compact disabled by default.
- Confirm shared Twilio account, India routing and applicable registration requirements before paid live testing.
- Test custom English, Hindi and Bengali SMS, official URLs and actual costs.
- Scheme verification audit deferred; coordinate with M3 without bypassing verification safeguards.
- Complete native-language, TTS, concurrency and interruption QA.

## 21. Conclusion

The initial feasibility test successfully demonstrated predefined SMS sending and physical delivery to a verified Indian mobile number using Twilio.

The reusable messaging implementation now supports deterministic multilingual formatting, segment estimation, consent validation, duplicate dispatch protection, Twilio submission, receipt storage and delivery tracking.

All 522 automated tests passed on the current local development baseline. The delivery tracking implementation was additionally verified using the actual Twilio API.

However, personalized multilingual SMS delivery remains unverified because the current trial account restricts custom messaging.

Secure voice integration, production routing confirmation, scheme verification and final end-to-end testing remain necessary before the messaging component can be considered deployment-ready.
