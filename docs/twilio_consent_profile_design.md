# Twilio consent and profile design

**Haq Mera AI · M4 · Ready for team review**

The Twilio caller can get scheme guidance without a saved profile. A saved profile lets a returning user reuse their details for eligibility checks and choose whether to receive future scheme alerts. This screen flow assumes a mobile web interface for profile management alongside the phone call.

## User flow

```mermaid
flowchart TD
    A["Scheme guidance"] --> B["Offer to save a profile"]
    B -->|"Continue without saving"| C["Continue as a guest"]
    B -->|"Agree and continue"| D["Enter profile details"]
    D -->|"Save profile"| E["Manage profile"]
    D -->|"Cancel"| C
    E -->|"Edit profile"| H["Edit saved details"]
    H -->|"Save or cancel"| E
    E -->|"SMS preferences"| F["Choose future alerts"]
    E -->|"Withdraw consent or delete"| G["Confirm profile change"]
```

## Screen designs

| Screen | What the user sees | What happens |
|---|---|---|
| **Save a profile** | “Save your scheme-check details so you can reuse them later. You can change your choices or withdraw permission from your profile.” Actions are **Agree and continue** and **Continue without saving**. | Agreeing opens the form. Details are saved only after the user submits it successfully. Continuing without saving returns to guidance without creating a profile. |
| **Profile details** | Only fields relevant to scheme guidance, with clear required and optional labels. Actions are **Save profile** and **Cancel**. | Use the fields agreed with M3. Keep identity numbers, bank details, OTPs, and the SMS destination out of the eligibility form. Show validation next to the relevant field. Confirm success only after the save succeeds. Cancel discards edits and returns to guidance or the saved profile, depending on how the form was opened. |
| **Manage profile** | Current details and actions for **Edit profile**, **SMS preferences**, **Withdraw consent**, and **Delete profile**. | A returning user opens their own profile through the agreed sign-in or caller-verification flow. Explain the effect of withdrawal or deletion before confirmation. Withdrawal stops use of the saved profile and future alerts. Deletion removes the saved profile. |
| **SMS preferences** | “Choose which future scheme alerts you want by SMS.” Controls for **Scheme updates** and **Deadline reminders**, with **Save preferences**. | New profiles start with alerts off. Use a verified recipient for SMS. Turning a preference off stops that type of future alert while keeping the profile available for guidance. If the recipient is unverified, show that alerts are inactive until verification is complete. |

## SMS during a call

After giving an action plan, the agent can ask, “Would you like me to send these application steps by SMS to your verified number?” An explicit yes applies to that action plan only. If the caller declines, the number is unverified, or SMS is unavailable, provide the steps by voice.

Profile storage, a one-time action-plan SMS, and future scheme alerts each have their own choice. For example, agreeing to save a profile leaves future alerts off, and declining profile storage still allows the caller to request a one-time SMS to a verified number.

## Acceptance checks

| Scenario | Expected result |
|---|---|
| The caller declines profile storage or cancels a new profile | Scheme guidance remains available and no profile is created. |
| The user agrees, saves details, then edits their profile | The interface confirms each successful save. Future alerts stay off until the user opts in. |
| A profile save fails | The screen shows a retry message and keeps the entered values in the current form. |
| The caller approves one action-plan SMS | That choice applies to the current plan only. Future alert preferences stay as selected. |
| The user opts out of deadline reminders | Deadline SMS stops. The profile and the scheme-update preference remain available. |
| The user withdraws consent or deletes the profile | Subsequent guidance stops using the saved details and future profile-based alerts stop. |

## Implementation handoff

Build the screens against mock data. Confirm the approved profile fields and preference names with M3, the verified profile entry point with M1, and the one-time SMS prompt with M2. Use the profile API proposal as the integration reference.

- [Twilio profile and monitoring proposal](https://github.com/mishrasaurabh1211-ai/Twilio/pull/7)
- [Twilio messaging integration guide](https://github.com/mishrasaurabh1211-ai/Twilio/blob/main/docs/messaging_integration.md)
