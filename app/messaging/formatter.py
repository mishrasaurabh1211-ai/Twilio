from datetime import date, datetime, timedelta, timezone

from app.contracts import ActionPlanResult, Language


TRANSLATIONS = {
    Language.EN: {
        "code": "en",
        "intro": "You may be eligible for the following schemes:",
        "status": "Application status",
        "deadline": "Deadline",
        "mandatory": "Required documents",
        "optional": "Optional documents",
        "link": "Application link",
        "offline": "Offline application",
        "disclaimer": (
            "Preliminary guidance only; "
            "not an official government approval."
        ),
        "statuses": {
            "open": "Open",
            "closed": "Closed",
            "rolling": "Rolling",
            "unknown": "Unknown",
        },
    },

    Language.HI: {
        "code": "hi",
        "intro": "आप निम्नलिखित योजनाओं के लिए पात्र हो सकते हैं:",
        "status": "आवेदन की स्थिति",
        "deadline": "अंतिम तिथि",
        "mandatory": "आवश्यक दस्तावेज़",
        "optional": "वैकल्पिक दस्तावेज़",
        "link": "आवेदन लिंक",
        "offline": "ऑफलाइन आवेदन",
        "disclaimer": (
            "यह केवल प्रारंभिक मार्गदर्शन है; "
            "आधिकारिक सरकारी स्वीकृति नहीं।"
        ),
        "statuses": {
            "open": "आवेदन खुले हैं",
            "closed": "आवेदन बंद हैं",
            "rolling": "निरंतर आवेदन",
            "unknown": "अज्ञात",
        },
    },

    Language.BN: {
        "code": "bn",
        "intro": "আপনি নিম্নলিখিত প্রকল্পগুলির জন্য যোগ্য হতে পারেন:",
        "status": "আবেদনের অবস্থা",
        "deadline": "শেষ তারিখ",
        "mandatory": "প্রয়োজনীয় নথি",
        "optional": "ঐচ্ছিক নথি",
        "link": "আবেদনের লিঙ্ক",
        "offline": "অফলাইন আবেদন",
        "disclaimer": (
            "এটি শুধুমাত্র প্রাথমিক নির্দেশনা; "
            "সরকারি অনুমোদন নয়।"
        ),
        "statuses": {
            "open": "আবেদন চলছে",
            "closed": "আবেদন বন্ধ",
            "rolling": "ধারাবাহিক আবেদন",
            "unknown": "অজানা",
        },
    },
}


DEFAULT_DISCLAIMER = TRANSLATIONS[Language.EN]["disclaimer"]



SAFETY = {
    Language.EN: {
        "confirm": "Confirm current requirements before applying.",
        "closed": "Applications are recorded as closed. Do not apply now.",
        "unknown": "Confirm application availability before applying.",
        "expired": "The recorded deadline has passed. Confirm a new deadline before applying.",
        "invalid": "The recorded deadline is unclear. Confirm it before applying.",
        "mandatory": "Required documents for reference",
        "optional": "Optional documents for reference",
        "link": "Website for reference",
    },
    Language.HI: {
        "confirm": "आवेदन से पहले वर्तमान आवश्यकताओं की पुष्टि करें।",
        "closed": "रिकॉर्ड के अनुसार आवेदन बंद हैं। अभी आवेदन न करें।",
        "unknown": "आवेदन से पहले उसकी उपलब्धता की पुष्टि करें।",
        "expired": "दर्ज अंतिम तिथि बीत चुकी है। आवेदन से पहले नई तिथि की पुष्टि करें।",
        "invalid": "दर्ज अंतिम तिथि स्पष्ट नहीं है। आवेदन से पहले पुष्टि करें।",
        "mandatory": "संदर्भ के लिए आवश्यक दस्तावेज़",
        "optional": "संदर्भ के लिए वैकल्पिक दस्तावेज़",
        "link": "संदर्भ के लिए वेबसाइट",
    },
    Language.BN: {
        "confirm": "আবেদনের আগে বর্তমান প্রয়োজনীয়তা যাচাই করুন।",
        "closed": "নথি অনুযায়ী আবেদন বন্ধ। এখন আবেদন করবেন না।",
        "unknown": "আবেদনের আগে আবেদন গ্রহণ করা হচ্ছে কি না যাচাই করুন।",
        "expired": "নথিভুক্ত শেষ তারিখ পেরিয়ে গেছে। আবেদনের আগে নতুন তারিখ যাচাই করুন।",
        "invalid": "নথিভুক্ত শেষ তারিখ স্পষ্ট নয়। আবেদনের আগে যাচাই করুন।",
        "mandatory": "তথ্যসূত্র হিসেবে প্রয়োজনীয় নথি",
        "optional": "তথ্যসূত্র হিসেবে ঐচ্ছিক নথি",
        "link": "তথ্যসূত্র হিসেবে ওয়েবসাইট",
    },
}


COMPACT_LABELS = {
    Language.EN: {"intro": "Potential eligibility:", "status": "Status", "mandatory": "Required docs", "link": "Apply link", "offline": "Offline", "reference_docs": "Required docs (reference)", "reference_link": "Reference website", "omitted": "Check optional/conditional docs."},
    Language.HI: {"intro": "संभावित पात्रता:", "status": "स्थिति", "mandatory": "ज़रूरी दस्तावेज़", "link": "आवेदन लिंक", "offline": "ऑफलाइन", "reference_docs": "संदर्भ: ज़रूरी दस्तावेज़", "reference_link": "संदर्भ वेबसाइट", "omitted": "वैकल्पिक/सशर्त दस्तावेज़ जाँचें।"},
    Language.BN: {"intro": "সম্ভাব্য যোগ্যতা:", "status": "অবস্থা", "mandatory": "প্রয়োজনীয় নথি", "link": "আবেদন লিঙ্ক", "offline": "অফলাইন", "reference_docs": "তথ্যসূত্র: প্রয়োজনীয় নথি", "reference_link": "তথ্যসূত্র: ওয়েবসাইট", "omitted": "ঐচ্ছিক/শর্তসাপেক্ষ নথি যাচাই করুন।"},
}


def _application_condition(scheme, as_of: date) -> str:
    if scheme.application_status in {"closed", "unknown"}:
        return scheme.application_status
    if scheme.deadline:
        try:
            deadline = date.fromisoformat(scheme.deadline)
            if deadline.isoformat() != scheme.deadline:
                return "invalid"
        except ValueError:
            return "invalid"
        if deadline < as_of:
            return "expired"
    return "confirm"


def format_sms(
    plan: ActionPlanResult,
    language: Language = Language.EN,
    *,
    as_of: date | None = None,
    compact: bool = False
) -> str:
    """Convert an actionable scheme plan into localized SMS text."""

    if language not in TRANSLATIONS:
        raise ValueError("Unsupported SMS language.")

    if not plan.ok:
        raise ValueError("Cannot format an unsuccessful action plan.")

    if not plan.actionable_schemes:
        raise ValueError("No actionable schemes available.")

    if as_of is None:
        as_of = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()

    labels = TRANSLATIONS[language]
    safety = SAFETY[language]
    if compact:
        labels = {**labels, **COMPACT_LABELS[language]}
        safety = {**safety, "mandatory": labels["reference_docs"],
                  "link": labels["reference_link"]}
    lang_code = labels["code"]

    lines = [
        "Haq Mera AI",
        labels["intro"],
    ]

    for index, scheme in enumerate(plan.actionable_schemes, start=1):

        name = (
            scheme.localized_names.get(lang_code)
            or scheme.localized_names.get("en")
            or scheme.scheme_id
        )

        if not compact:
            lines.append("")
        lines.append(f"{index}. {name}")

        status = labels["statuses"][scheme.application_status]
        lines.append(f"{labels['status']}: {status}")

        if scheme.deadline:
            lines.append(
                f"{labels['deadline']}: {scheme.deadline}"
            )

        condition = _application_condition(scheme, as_of)
        active = condition == "confirm"
        lines.append(safety[condition])
        field_labels = labels if active else safety

        if scheme.documents.mandatory:
            documents = ", ".join(scheme.documents.mandatory)
            lines.append(f"{field_labels['mandatory']}: {documents}")

        if compact and scheme.documents.optional:
            lines.append(labels["omitted"])
        elif scheme.documents.optional:
            documents = ", ".join(scheme.documents.optional)
            lines.append(f"{field_labels['optional']}: {documents}")

        if scheme.application_link:
            lines.append(
                f"{field_labels['link']}: {scheme.application_link}"
            )

        if active and scheme.offline_steps:
            lines.append(f"{labels['offline']}:")

            for step in scheme.offline_steps:
                lines.append(
                    f"- {step.office_type}, {step.jurisdiction}: "
                    f"{step.procedure}"
                )

    if not compact:
        lines.append("")

    if plan.disclaimer == DEFAULT_DISCLAIMER:
        lines.append(labels["disclaimer"])
    else:
        lines.append(labels["disclaimer"])
        if plan.disclaimer and plan.disclaimer != labels["disclaimer"]:
            lines.append(plan.disclaimer)

    return "\n".join(lines)
