# Haq Mera AI – SMS Feasibility and Implementation Report

**Owner:** M4 – Messaging, UX and QA

**Initial testing date:** 19 December 2026

**Last updated:** 20 December 2026

**Branch:** `m4/sms-integration`

**Status:** Local SMS implementation and live delivery-status verification completed; spoken fallback and team integration pending.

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
- Closed and unknown application statuses require additional guidance safeguards.
- Compact message formatting has not yet been implemented.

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
- Multipart boundary handling for multi-unit characters requires further hardening.
- Actual messaging costs have not been established.
- Compact formatting is required to reduce unnecessarily long messages.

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

All tests passed on the local M4 branch before synchronization with the latest remote main.

| Test file | Passed |
|---|---:|
| `test_sms_formatter.py` | 16 |
| `test_sms_segments.py` | 31 |
| `test_sms_service.py` | 33 |
| `test_sms_dispatcher.py` | 47 |
| `test_sms_receipts.py` | 33 |
| `test_sms_delivery.py` | 52 |
| `test_sms_tracking.py` | 26 |
| **Total M4 tests** | **238** |
| Existing team tests | 14 |
| **Complete test suite** | **252** |

Latest verification command:

```bash
python -m pytest -q
```

Result:

```text
252 passed in 7.12s
```

The tests cover formatting, encoding, segment limits, mocked submission, provider errors, consent validation, duplicate dispatch prevention, receipt storage, status mapping and delivery tracking.

An integrated mocked test verifies the workflow from SMS dispatch through receipt retention and delivery confirmation.

Automated messaging tests use mocked provider responses and do not send actual SMS messages.

The passing test count does not establish production readiness or compatibility with unmerged teammate changes.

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

## 17. Proposed Spoken Fallback

The spoken fallback is currently at the design stage.

If SMS submission is blocked, fails, remains uncertain or cannot be confirmed, the voice assistant should accurately explain the messaging outcome and provide useful application guidance verbally.

The spoken guidance should include:

- Scheme name.
- Application status.
- Application deadline, if available.
- Required documents.
- Relevant application instructions.
- Official website guidance.
- Verified offline application alternatives, where available.
- Preliminary eligibility disclaimer.

The fallback should support English, Hindi and Bengali using deterministic response templates.

Different responses are required for consent declined, recipient not verified, submission rejected, submission uncertain, delivery pending, delivery failed and delivery confirmed.

Example confirmed submission failure response:

> I could not send the text message. I can explain the application steps and required documents to you over this call instead.

The fallback must not falsely claim successful submission or delivery.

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

### 18.1 Integration Branch Observations

Source inspection of `feat/wire-m2-controller` identified the following issues:

1. Controller initialization omits required toolkit and provider arguments.
2. The adapter uses a generic session object instead of the shared `SessionState`.
3. Spoken response extraction does not explicitly handle `TurnOutput.chunks`.
4. Proposed SMS actions are not executed by the adapter.
5. Cancellation of an asynchronous response task may not stop an underlying synchronous controller thread.
6. Existing adapter tests use fake controllers rather than the actual shared controller and response contracts.

These observations were identified through source inspection and have not been reproduced by executing the integration branch.

The teammate-owned integration files have not been modified by M4.

## 19. Implementation Status

| Task | Status |
|---|---|
| Initial Twilio feasibility testing | Completed |
| Environment configuration | Completed |
| Predefined trial SMS delivery | Verified live |
| Multilingual SMS formatter | Implemented and tested |
| SMS segment estimation | Implemented and tested |
| Reusable Twilio messaging service | Implemented and tested |
| Consent validation | Implemented and tested |
| Duplicate dispatch protection | Implemented and tested |
| Receipt storage | Implemented and tested |
| Delivery status handling | Implemented and tested |
| Integrated messaging workflow | Verified using mocks |
| Live delivery status retrieval | Verified live |
| Automated tests | 252 passed |
| Spoken fallback design | Completed |
| Spoken fallback implementation | Pending |
| Latest main synchronization | Pending |
| Voice-agent-SMS integration | Pending |
| Live custom English SMS | Blocked by trial restriction |
| Live Hindi and Bengali SMS | Deferred |
| Production routing and regulatory confirmation | Pending |
| Official government URL delivery | Not verified |
| Actual messaging costs | Not verified |
| Final pull request | Pending |

## 20. Remaining Tasks

### Messaging development

- Implement multilingual spoken SMS status messages.
- Implement voice-friendly application plan formatting.
- Implement and test spoken fallback orchestration.
- Improve multipart segment boundary estimation.
- Introduce compact SMS formatting.
- Improve guidance for closed and unknown application statuses.
- Harden exception handling and uncertain submission behavior.

### Repository and integration

- Create a local Git checkpoint.
- Synchronize the M4 branch with the latest main.
- Install updated team dependencies.
- Revalidate the complete test suite.
- Coordinate voice-agent-SMS integration with M1 and M2.
- Complete concurrency, interruption and security testing.
- Complete documentation and submit a pull request.

### Live messaging and deployment

- Confirm the shared Twilio account strategy.
- Confirm India-specific routing and regulatory requirements.
- Obtain team approval before upgrading the account.
- Verify custom message support.
- Test actual English, Hindi and Bengali SMS delivery.
- Verify official government URL delivery.
- Verify actual messaging costs.

### Additional M4 QA workstream

- Confirm ownership of the government scheme verification checklist with M3.
- Audit scheme eligibility rules against official government sources.
- Verify source links, exclusions, deadlines and application procedures.
- Do not mark scheme records as verified without sufficient supporting evidence.

## 21. Conclusion

The initial feasibility test successfully demonstrated predefined SMS sending and physical delivery to a verified Indian mobile number using Twilio.

The reusable messaging implementation now supports deterministic multilingual formatting, segment estimation, consent validation, duplicate dispatch protection, Twilio submission, receipt storage and delivery tracking.

All 252 automated tests passed on the current local development baseline. The delivery tracking implementation was additionally verified using the actual Twilio API.

However, personalized multilingual SMS delivery remains unverified because the current trial account restricts custom messaging.

Spoken fallback, repository synchronization, secure voice integration, production routing confirmation and final end-to-end testing remain necessary before the messaging component can be considered deployment-ready.
