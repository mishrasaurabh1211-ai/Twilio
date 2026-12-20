from datetime import date, datetime, timedelta, timezone

from app.messaging.formatter import _application_condition, SAFETY
from urllib.parse import urlsplit

from app.contracts import (
    ActionPlanResult,
    ConsentState,
    Language,
    SendPlanResult,
    SendState,
    SessionState,
)


# Each response contains English, Hindi and Bengali versions.

STATUS_MESSAGES = {
    "consent_declined": {
        Language.EN: (
            "I will not send an SMS. "
            "I can explain the next steps over this call."
        ),
        Language.HI: (
            "मैं एसएमएस नहीं भेजूँगा। "
            "मैं इसी कॉल पर आपको आगे के कदम समझा सकता हूँ।"
        ),
        Language.BN: (
            "আমি এসএমএস পাঠাব না। "
            "এই কলেই আপনাকে পরবর্তী পদক্ষেপগুলি বুঝিয়ে দিতে পারি।"
        ),
    },

    "consent_required": {
        Language.EN: (
            "I need your permission before sending an SMS."
        ),
        Language.HI: (
            "एसएमएस भेजने से पहले मुझे आपकी अनुमति चाहिए।"
        ),
        Language.BN: (
            "এসএমএস পাঠানোর আগে আপনার অনুমতি প্রয়োজন।"
        ),
    },

    "consent_granted": {
        Language.EN: (
            "Thank you for giving permission to send an SMS."
        ),
        Language.HI: (
            "एसएमएस भेजने की अनुमति देने के लिए धन्यवाद।"
        ),
        Language.BN: (
            "এসএমএস পাঠানোর অনুমতি দেওয়ার জন্য ধন্যবাদ।"
        ),
    },

    "consent_invalidated": {
        Language.EN: (
            "Your information or application plan has changed. "
            "I need your permission again before sending an SMS."
        ),
        Language.HI: (
            "आपकी जानकारी या आवेदन योजना बदल गई है। "
            "एसएमएस भेजने से पहले मुझे फिर से आपकी अनुमति चाहिए।"
        ),
        Language.BN: (
            "আপনার তথ্য বা আবেদন পরিকল্পনা পরিবর্তিত হয়েছে। "
            "এসএমএস পাঠানোর আগে আবার আপনার অনুমতি প্রয়োজন।"
        ),
    },

    "recipient_not_verified": {
        Language.EN: (
            "I could not verify your phone number for SMS. "
            "I can explain the details over this call."
        ),
        Language.HI: (
            "मैं एसएमएस के लिए आपके फोन नंबर की पुष्टि नहीं कर सका। "
            "मैं इसी कॉल पर आपको जानकारी दे सकता हूँ।"
        ),
        Language.BN: (
            "এসএমএস পাঠানোর জন্য আপনার ফোন নম্বর যাচাই করতে পারিনি। "
            "এই কলেই আপনাকে বিস্তারিত জানাতে পারি।"
        ),
    },

    "segment_limit_exceeded": {
        Language.EN: (
            "The message is too long to send within our SMS limit. "
            "I can explain the details over this call."
        ),
        Language.HI: (
            "यह संदेश हमारी एसएमएस सीमा से अधिक लंबा है। "
            "मैं इसी कॉल पर आपको पूरी जानकारी दे सकता हूँ।"
        ),
        Language.BN: (
            "বার্তাটি আমাদের এসএমএস সীমার তুলনায় বেশি দীর্ঘ। "
            "এই কলেই আপনাকে বিস্তারিত জানাতে পারি।"
        ),
    },

    "submission_failed": {
        Language.EN: (
            "I could not successfully send the SMS. "
            "I can explain the next steps over this call."
        ),
        Language.HI: (
            "मैं सफलतापूर्वक एसएमएस नहीं भेज सका। "
            "मैं इसी कॉल पर आपको आगे के कदम समझा सकता हूँ।"
        ),
        Language.BN: (
            "আমি সফলভাবে এসএমএস পাঠাতে পারিনি। "
            "এই কলেই আপনাকে পরবর্তী পদক্ষেপগুলি বুঝিয়ে দিতে পারি।"
        ),
    },

    "submission_uncertain": {
        Language.EN: (
            "I could not confirm whether the SMS was submitted. "
            "I will not automatically send another SMS. "
            "I can explain the details over this call."
        ),
        Language.HI: (
            "मैं पुष्टि नहीं कर सका कि एसएमएस भेजा गया है या नहीं। "
            "मैं अपने आप दूसरा एसएमएस नहीं भेजूँगा। "
            "मैं इसी कॉल पर आपको जानकारी दे सकता हूँ।"
        ),
        Language.BN: (
            "এসএমএস পাঠানো হয়েছে কি না, তা নিশ্চিত করতে পারিনি। "
            "আমি স্বয়ংক্রিয়ভাবে আরেকটি এসএমএস পাঠাব না। "
            "এই কলেই আপনাকে বিস্তারিত জানাতে পারি।"
        ),
    },

    "delivery_pending": {
        Language.EN: (
            "The SMS request has been submitted, "
            "but delivery is not yet confirmed."
        ),
        Language.HI: (
            "एसएमएस भेजने का अनुरोध स्वीकार कर लिया गया है, "
            "लेकिन उसके पहुँचने की पुष्टि अभी नहीं हुई है।"
        ),
        Language.BN: (
            "এসএমএস পাঠানোর অনুরোধ গ্রহণ করা হয়েছে, "
            "তবে সেটি পৌঁছেছে কি না এখনও নিশ্চিত নয়।"
        ),
    },

    "delivery_confirmed": {
        Language.EN: (
            "Your SMS has been delivered."
        ),
        Language.HI: (
            "आपका एसएमएस पहुँच गया है।"
        ),
        Language.BN: (
            "আপনার এসএমএস পৌঁছে গেছে।"
        ),
    },

    "delivery_failed": {
        Language.EN: (
            "The SMS could not be delivered. "
            "I can explain the details over this call."
        ),
        Language.HI: (
            "एसएमएस आप तक नहीं पहुँच सका। "
            "मैं इसी कॉल पर आपको जानकारी दे सकता हूँ।"
        ),
        Language.BN: (
            "এসএমএসটি আপনার কাছে পৌঁছায়নি। "
            "এই কলেই আপনাকে বিস্তারিত জানাতে পারি।"
        ),
    },

    "status_fetch_failed": {
        Language.EN: (
            "I could not check the SMS delivery status. "
            "I can explain the details over this call."
        ),
        Language.HI: (
            "मैं एसएमएस पहुँचने की स्थिति की जाँच नहीं कर सका। "
            "मैं इसी कॉल पर आपको जानकारी दे सकता हूँ।"
        ),
        Language.BN: (
            "এসএমএস পৌঁছানোর অবস্থা যাচাই করতে পারিনি। "
            "এই কলেই আপনাকে বিস্তারিত জানাতে পারি।"
        ),
    },

    "duplicate_request": {
        Language.EN: (
            "An SMS request has already been recorded for this call. "
            "I will not submit another SMS automatically."
        ),
        Language.HI: (
            "इस कॉल के लिए एसएमएस अनुरोध पहले ही दर्ज किया जा चुका है। "
            "मैं अपने आप दूसरा एसएमएस नहीं भेजूँगा।"
        ),
        Language.BN: (
            "এই কলের জন্য একটি এসএমএস অনুরোধ ইতিমধ্যেই নথিভুক্ত হয়েছে। "
            "আমি স্বয়ংক্রিয়ভাবে আরেকটি এসএমএস পাঠাব না।"
        ),
    },

    "plan_unavailable": {
        Language.EN: (
            "I do not have a current application plan to share. "
            "We need to review your information first."
        ),
        Language.HI: (
            "मेरे पास साझा करने के लिए वर्तमान आवेदन योजना नहीं है। "
            "हमें पहले आपकी जानकारी की समीक्षा करनी होगी।"
        ),
        Language.BN: (
            "জানানোর মতো বর্তমান আবেদন পরিকল্পনা আমার কাছে নেই। "
            "আগে আপনার তথ্য পর্যালোচনা করতে হবে।"
        ),
    },

    "no_actionable_schemes": {
        Language.EN: (
            "There are no application steps available to share at present."
        ),
        Language.HI: (
            "फिलहाल साझा करने के लिए आवेदन के कोई चरण उपलब्ध नहीं हैं।"
        ),
        Language.BN: (
            "এই মুহূর্তে জানানোর মতো কোনো আবেদন পদ্ধতি উপলব্ধ নেই।"
        ),
    },

    "sms_not_submitted": {
        Language.EN: (
            "An SMS has not been submitted for this request."
        ),
        Language.HI: (
            "इस अनुरोध के लिए अभी एसएमएस नहीं भेजा गया है।"
        ),
        Language.BN: (
            "এই অনুরোধের জন্য এখনও এসএমএস পাঠানো হয়নি।"
        ),
    },

    "unexpected_error": {
        Language.EN: (
            "I could not complete the SMS request. "
            "I can explain the details over this call."
        ),
        Language.HI: (
            "मैं एसएमएस अनुरोध पूरा नहीं कर सका। "
            "मैं इसी कॉल पर आपको जानकारी दे सकता हूँ।"
        ),
        Language.BN: (
            "আমি এসএমএস অনুরোধটি সম্পূর্ণ করতে পারিনি। "
            "এই কলেই আপনাকে বিস্তারিত জানাতে পারি।"
        ),
    },
}


# Map dispatcher error codes to caller-friendly messages.

DISPATCH_ERROR_MESSAGES = {
    "RECIPIENT_NOT_VERIFIED": "recipient_not_verified",
    "INVALID_RECIPIENT": "recipient_not_verified",

    "CONSENT_NOT_GRANTED": "consent_required",
    "CONSENT_REVISION_MISMATCH": "consent_invalidated",

    "NO_ACTION_PLAN": "plan_unavailable",
    "PLAN_MISMATCH": "plan_unavailable",
    "INVALID_ACTION_PLAN": "plan_unavailable",
    "NO_ACTIONABLE_SCHEMES": "no_actionable_schemes",

    "ALREADY_CLAIMED_OR_SENT": "duplicate_request",
    "RECEIPT_ALREADY_EXISTS": "duplicate_request",

    "SEGMENT_LIMIT_EXCEEDED": "segment_limit_exceeded",

    "SUBMISSION_UNCERTAIN": "submission_uncertain",
    "INVALID_PROVIDER_MESSAGE_SID": "submission_uncertain",
    "RECEIPT_CONFLICT": "submission_uncertain",
    "UNKNOWN_PROVIDER_STATUS": "submission_uncertain",

    "SMS_FAILED": "submission_failed",

    "INVALID_SEGMENT_LIMIT": "unexpected_error",
    "INVALID_COMPACT_CONFIGURATION": "unexpected_error",
    "SMS_FORMATTING_FAILED": "unexpected_error",
    "DISPATCH_NOT_ALLOWED": "unexpected_error",
    "DISPATCH_CLAIM_FAILED": "unexpected_error",
}


def get_status_text(
    message_key: str,
    language: Language = Language.EN,
) -> str:
    """Return a predefined message in the requested language."""

    if language not in Language.__members__.values():
        raise ValueError("Unsupported spoken response language.")

    if message_key not in STATUS_MESSAGES:
        raise ValueError("Unknown spoken response message.")

    return STATUS_MESSAGES[message_key][language]


def get_consent_message(
    consent_state: ConsentState,
    language: Language = Language.EN,
) -> str:
    """Generate a response for the current consent state."""

    consent_messages = {
        ConsentState.NOT_ASKED: "consent_required",
        ConsentState.PENDING: "consent_required",
        ConsentState.GRANTED: "consent_granted",
        ConsentState.DECLINED: "consent_declined",
        ConsentState.INVALIDATED: "consent_invalidated",
    }

    if consent_state not in consent_messages:
        raise ValueError("Unsupported consent state.")

    return get_status_text(
        consent_messages[consent_state],
        language,
    )


def get_sms_status_message(
    result: SendPlanResult,
    language: Language = Language.EN,
    *,
    consent_state: ConsentState | None = None,
) -> str:
    """Generate a truthful response for an SMS dispatch result."""

    # Handle unsuccessful dispatch before checking success states.

    if not result.ok:

        # Distinguish declined and invalidated consent.

        if result.error_code == "CONSENT_NOT_GRANTED":
            if consent_state == ConsentState.DECLINED:
                return get_status_text(
                    "consent_declined", language
                )

            if consent_state == ConsentState.INVALIDATED:
                return get_status_text(
                    "consent_invalidated", language
                )

        # Handle known application-level errors.

        message_key = DISPATCH_ERROR_MESSAGES.get(
            result.error_code
        )

        if message_key is not None:
            return get_status_text(message_key, language)

        # Handle provider-specific failure codes.

        if result.send_state == SendState.FAILED:
            return get_status_text(
                "submission_failed", language
            )

        # A claimed request may have an uncertain outcome.

        if result.send_state == SendState.CLAIMED:
            return get_status_text(
                "submission_uncertain", language
            )

        return get_status_text(
            "unexpected_error", language
        )

    # Handle successful dispatch results.

    # Contradictory results must not produce a success claim.

    if result.error_code is not None:
        return get_status_text(
            "unexpected_error", language
        )

    if result.send_state == SendState.DELIVERED:
        return get_status_text(
            "delivery_confirmed", language
        )

    if result.send_state == SendState.SENT:
        return get_status_text(
            "delivery_pending", language
        )

    if result.send_state == SendState.CLAIMED:
        return get_status_text(
            "submission_uncertain", language
        )

    return get_status_text(
        "unexpected_error", language
    )


def get_delivery_status_message(
    result: dict,
    language: Language = Language.EN,
) -> str:
    """Generate a response for a delivery tracking result."""

    # A failed status lookup is not a failed SMS.

    if result.get("ok") is not True:
        if result.get("error_code") == "SMS_NOT_SUBMITTED":
            return get_status_text(
                "sms_not_submitted", language
            )

        return get_status_text(
            "status_fetch_failed", language
        )

    if result.get("error_code") is not None:
        return get_status_text(
            "status_fetch_failed", language
        )

    state = result.get("send_state")

    if state == SendState.DELIVERED:
        return get_status_text(
            "delivery_confirmed", language
        )

    if state == SendState.SENT:
        return get_status_text(
            "delivery_pending", language
        )

    if state == SendState.FAILED:
        return get_status_text(
            "delivery_failed", language
        )

    if state == SendState.CLAIMED:
        return get_status_text(
            "submission_uncertain", language
        )

    return get_status_text(
        "status_fetch_failed", language
    )


# Spoken labels are separate from the written SMS format.
SPOKEN_LABELS = {
    Language.EN: {
        "code": "en",
        "intro": "You may be eligible for the following schemes.",
        "open": "The recorded application status is open.",
        "rolling": "The recorded application status is rolling.",
        "closed": "Applications are recorded as closed. Do not apply now.",
        "unknown": "Application availability is unknown. Confirm before applying.",
        "deadline": "Recorded deadline",
        "mandatory": "Required documents listed in the record",
        "optional": "Optional or conditional documents listed in the record",
        "website": "Recorded website domain for reference",
        "offline": "Recorded offline application procedure",
        "confirm": "Confirm current requirements and dates with the relevant government authority before applying.",
        "disclaimer": "Preliminary guidance only; not an official government approval.",
        "followup": "More information is needed to assess some other schemes.",
        "mixed": "",
    },
    Language.HI: {
        "code": "hi",
        "intro": "आप निम्नलिखित योजनाओं के लिए पात्र हो सकते हैं।",
        "open": "रिकॉर्ड के अनुसार आवेदन खुले हैं।",
        "rolling": "रिकॉर्ड के अनुसार आवेदन निरंतर स्वीकार किए जाते हैं।",
        "closed": "रिकॉर्ड के अनुसार आवेदन बंद हैं। अभी आवेदन न करें।",
        "unknown": "आवेदन की स्थिति ज्ञात नहीं है। आवेदन से पहले पुष्टि करें।",
        "deadline": "रिकॉर्ड में दर्ज अंतिम तिथि",
        "mandatory": "रिकॉर्ड में दर्ज आवश्यक दस्तावेज़",
        "optional": "रिकॉर्ड में दर्ज वैकल्पिक या सशर्त दस्तावेज़",
        "website": "संदर्भ के लिए रिकॉर्ड में दर्ज वेबसाइट का डोमेन",
        "offline": "रिकॉर्ड में दर्ज ऑफलाइन आवेदन प्रक्रिया",
        "confirm": "आवेदन से पहले संबंधित सरकारी प्राधिकरण से वर्तमान आवश्यकताओं और तिथियों की पुष्टि करें।",
        "disclaimer": "यह केवल प्रारंभिक मार्गदर्शन है; आधिकारिक सरकारी स्वीकृति नहीं।",
        "followup": "कुछ अन्य योजनाओं की पात्रता जाँचने के लिए अधिक जानकारी चाहिए।",
        "mixed": "दस्तावेज़ों और प्रक्रियाओं की कुछ जानकारी अंग्रेज़ी में है।",
    },
    Language.BN: {
        "code": "bn",
        "intro": "আপনি নিম্নলিখিত প্রকল্পগুলির জন্য যোগ্য হতে পারেন।",
        "open": "নথিভুক্ত তথ্য অনুযায়ী আবেদন চলছে।",
        "rolling": "নথিভুক্ত তথ্য অনুযায়ী ধারাবাহিকভাবে আবেদন গ্রহণ করা হয়।",
        "closed": "নথিভুক্ত তথ্য অনুযায়ী আবেদন বন্ধ। এখন আবেদন করবেন না।",
        "unknown": "আবেদনের অবস্থা জানা নেই। আবেদন করার আগে নিশ্চিত করুন।",
        "deadline": "নথিভুক্ত শেষ তারিখ",
        "mandatory": "নথিভুক্ত প্রয়োজনীয় নথি",
        "optional": "নথিভুক্ত ঐচ্ছিক বা শর্তসাপেক্ষ নথি",
        "website": "তথ্যসূত্র হিসেবে নথিভুক্ত ওয়েবসাইটের ডোমেন",
        "offline": "নথিভুক্ত অফলাইন আবেদন পদ্ধতি",
        "confirm": "আবেদন করার আগে সংশ্লিষ্ট সরকারি কর্তৃপক্ষের কাছে বর্তমান প্রয়োজনীয়তা ও তারিখ নিশ্চিত করুন।",
        "disclaimer": "এটি শুধুমাত্র প্রাথমিক নির্দেশনা; সরকারি অনুমোদন নয়।",
        "followup": "আরও কিছু প্রকল্পের যোগ্যতা যাচাই করতে অতিরিক্ত তথ্য প্রয়োজন।",
        "mixed": "নথি ও আবেদন পদ্ধতির কিছু তথ্য ইংরেজিতে রয়েছে।",
    },
}

MONTHS = {
    Language.EN: "January February March April May June July August September October November December".split(),
    Language.HI: "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split(),
    Language.BN: "জানুয়ারি ফেব্রুয়ারি মার্চ এপ্রিল মে জুন জুলাই আগস্ট সেপ্টেম্বর অক্টোবর নভেম্বর ডিসেম্বর".split(),
}


def format_spoken_deadline(deadline: str, language: Language = Language.EN) -> str:
    """Format ISO dates without guessing other date formats."""
    if language not in MONTHS:
        raise ValueError("Unsupported spoken response language.")
    try:
        value = date.fromisoformat(deadline)
    except ValueError:
        return deadline
    if value.isoformat() != deadline:
        return deadline
    return f"{value.day} {MONTHS[language][value.month - 1]} {value.year}"


def format_spoken_plan(plan: ActionPlanResult, language: Language = Language.EN, *, as_of: date | None = None) -> str:
    """Render recorded plan details without asserting official verification."""
    if language not in SPOKEN_LABELS:
        raise ValueError("Unsupported spoken response language.")
    labels = SPOKEN_LABELS[language]
    if not plan.ok:
        return get_status_text("plan_unavailable", language)
    if not plan.actionable_schemes:
        text = get_status_text("no_actionable_schemes", language)
        if plan.follow_up_needed:
            text += " " + labels["followup"]
        return text

    if as_of is None:
        as_of = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
    lines = [labels["intro"]]
    if labels["mixed"]:
        lines.append(labels["mixed"])
    for scheme in plan.actionable_schemes:
        name = (scheme.localized_names.get(labels["code"])
                or scheme.localized_names.get("en") or scheme.scheme_id)
        lines.extend(["", name + ".", labels[scheme.application_status]])
        if scheme.deadline:
            lines.append(f'{labels["deadline"]}: {format_spoken_deadline(scheme.deadline, language)}.')
        condition = _application_condition(scheme, as_of)
        if condition in {"expired", "invalid"}:
            lines.append(SAFETY[language][condition])
        for key, documents in (("mandatory", scheme.documents.mandatory),
                               ("optional", scheme.documents.optional)):
            if documents:
                lines.append(labels[key] + ":")
                lines.extend(documents)
        if scheme.application_link:
            try:
                url = urlsplit(scheme.application_link)
                domain = url.hostname if url.scheme in {"http", "https"} and not url.username and not url.password else None
            except ValueError:
                domain = None
            if domain:
                lines.append(f'{labels["website"]}: {domain}.')
        lines.append(labels["confirm"])
        if condition == "confirm" and scheme.offline_steps:
            lines.append(labels["offline"] + ":")
            for step in scheme.offline_steps:
                lines.append(f"{step.office_type}, {step.jurisdiction}. {step.procedure}")
    if plan.follow_up_needed:
        lines.append(labels["followup"])
    lines.append(labels["disclaimer"])
    if plan.disclaimer and plan.disclaimer not in {SPOKEN_LABELS[Language.EN]["disclaimer"], labels["disclaimer"]}:
        lines.append(plan.disclaimer)
    return "\n".join(lines)


# Orchestration: callers must capture these revisions before starting work,
# serialize session access, and suppress obsolete replies before playback.

def _current_plan(session: SessionState, expected_profile_revision: int,
                  expected_plan_revision: str) -> ActionPlanResult | None:
    plan = session.action_plan
    if (session.profile.revision != expected_profile_revision
            or plan is None or not plan.ok
            or not expected_plan_revision
            or plan.plan_revision != expected_plan_revision):
        return None
    return plan


def _with_plan(session: SessionState, status: str,
               plan: ActionPlanResult | None) -> str:
    if plan is None:
        return get_status_text("plan_unavailable", session.language)
    return status + "\n\n" + format_spoken_plan(plan, session.language)


def build_consent_response(session: SessionState, *,
                           expected_profile_revision: int,
                           expected_plan_revision: str) -> str:
    """Explain consent; declining SMS does not prevent spoken guidance."""
    plan = _current_plan(session, expected_profile_revision, expected_plan_revision)
    if plan is None:
        return get_status_text("plan_unavailable", session.language)
    status = get_consent_message(session.consent_state, session.language)
    if session.consent_state == ConsentState.DECLINED:
        return _with_plan(session, status, plan)
    return status


def build_dispatch_response(session: SessionState, result: SendPlanResult, *,
                            expected_profile_revision: int,
                            expected_plan_revision: str,
                            include_spoken_plan: bool = False) -> str:
    """Explain a current dispatch result without resending anything."""
    plan = _current_plan(session, expected_profile_revision, expected_plan_revision)
    if (plan is None or result.plan_revision != expected_plan_revision
            or result.send_state != session.send_state):
        return get_status_text("plan_unavailable", session.language)
    status = get_sms_status_message(result, session.language,
                                    consent_state=session.consent_state)
    if session.consent_state == ConsentState.INVALIDATED:
        return get_status_text("consent_invalidated", session.language)
    if (result.error_code in {"CONSENT_REVISION_MISMATCH", "PLAN_MISMATCH",
                                     "NO_ACTION_PLAN", "INVALID_ACTION_PLAN"}):
        return status
    if result.error_code == "CONSENT_NOT_GRANTED" and session.consent_state != ConsentState.DECLINED:
        return status
    duplicate = result.error_code in {"ALREADY_CLAIMED_OR_SENT", "RECEIPT_ALREADY_EXISTS"}
    if include_spoken_plan or (not duplicate and (not result.ok
            or result.error_code is not None
            or result.send_state not in {SendState.SENT, SendState.DELIVERED})):
        return _with_plan(session, status, plan)
    return status


def build_delivery_response(session: SessionState, result: dict, *,
                            expected_profile_revision: int,
                            expected_plan_revision: str,
                            include_spoken_plan: bool = False) -> str:
    """Explain tracking results; missing receipt revision is not proof of delivery."""
    plan = _current_plan(session, expected_profile_revision, expected_plan_revision)
    if plan is None or session.consent_state == ConsentState.INVALIDATED:
        return get_status_text("plan_unavailable", session.language)
    revision = result.get("plan_revision")
    if (revision is not None and revision != expected_plan_revision
            or result.get("send_state") != session.send_state):
        return get_status_text("plan_unavailable", session.language)
    if result.get("ok") is True and revision != expected_plan_revision:
        status = get_status_text("status_fetch_failed", session.language)
        return _with_plan(session, status, plan)
    status = get_delivery_status_message(result, session.language)
    if (include_spoken_plan or result.get("ok") is not True
            or result.get("error_code") is not None
            or session.send_state not in {SendState.SENT, SendState.DELIVERED}):
        return _with_plan(session, status, plan)
    return status
