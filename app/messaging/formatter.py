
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


def format_sms(
    plan: ActionPlanResult,
    language: Language = Language.EN
) -> str:
    """Convert an actionable scheme plan into localized SMS text."""

    if language not in TRANSLATIONS:
        raise ValueError("Unsupported SMS language.")

    if not plan.ok:
        raise ValueError("Cannot format an unsuccessful action plan.")

    if not plan.actionable_schemes:
        raise ValueError("No actionable schemes available.")

    labels = TRANSLATIONS[language]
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

        lines.append("")
        lines.append(f"{index}. {name}")

        status = labels["statuses"][scheme.application_status]
        lines.append(f"{labels['status']}: {status}")

        if scheme.deadline:
            lines.append(
                f"{labels['deadline']}: {scheme.deadline}"
            )

        if scheme.documents.mandatory:
            documents = ", ".join(scheme.documents.mandatory)
            lines.append(f"{labels['mandatory']}: {documents}")

        if scheme.documents.optional:
            documents = ", ".join(scheme.documents.optional)
            lines.append(f"{labels['optional']}: {documents}")

        if scheme.application_link:
            lines.append(
                f"{labels['link']}: {scheme.application_link}"
            )

        if scheme.offline_steps:
            lines.append(f"{labels['offline']}:")

            for step in scheme.offline_steps:
                lines.append(
                    f"- {step.office_type}, {step.jurisdiction}: "
                    f"{step.procedure}"
                )

    lines.append("")

    if plan.disclaimer == DEFAULT_DISCLAIMER:
        lines.append(labels["disclaimer"])
    else:
        lines.append(labels["disclaimer"])
        if plan.disclaimer and plan.disclaimer != labels["disclaimer"]:
            lines.append(plan.disclaimer)

    return "\n".join(lines)
