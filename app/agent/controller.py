from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from app.agent.provider import LLMProvider
from app.agent.tools import AgentToolkit
from app.contracts import (
    ActionPlanResult,
    ConsentState,
    ConversationMessage,
    DialogueStage,
    Language,
    ReplyChunk,
    SendState,
    SessionState,
    SlotStatus,
    TurnOutput,
)
from app.knowledge.loader import ALLOWED_FIELDS
from app.messaging.fallback import build_consent_response, format_spoken_plan
from app.prompts.policy import (
    PRELIMINARY_DISCLAIMER,
    contains_prohibited_request,
    question_for_field,
    render_eligible_summary,
    render_ineligible_summary,
)


class DialogueController:
    """Deterministic orchestrator around LLMProvider + M3 AgentToolkit."""

    def __init__(self, toolkit: AgentToolkit, provider: LLMProvider) -> None:
        self._toolkit = toolkit
        self._provider = provider

    @staticmethod
    def _sms_unavailable_notice(session: SessionState, plan: ActionPlanResult) -> str:
        """Explain why another SMS cannot be sent on this call without misstating send status."""
        same_plan = session.consented_plan_revision == plan.plan_revision
        lang = session.language

        if session.send_state == SendState.FAILED:
            return {
                Language.HI: (
                    "इस कार्य-योजना के लिए एसएमएस प्रयास विफल रहा, इसलिए मैं आपको अगले कदम बोलकर बता रहा हूँ।"
                    if same_plan
                    else "इस कॉल के दौरान पहले का एसएमएस प्रयास विफल रहा था, इसलिए मैं इस कॉल पर दूसरा एसएमएस नहीं भेज सकता। मैं आपको इस योजना के अगले कदम बोलकर बता रहा हूँ।"
                ),
                Language.BN: (
                    "এই কর্মপরিকল্পনার জন্য এসএমএস প্রচেষ্টা ব্যর্থ হয়েছে, তাই আমি আপনাকে পরবর্তী ধাপগুলো মুখে বলে দিচ্ছি।"
                    if same_plan
                    else "এই কলে আগের একটি এসএমএস প্রচেষ্টা ব্যর্থ হয়েছিল, তাই আমি এই কলে আরেকটি এসএমএস পাঠাতে পারছি না। আমি আপনাকে এই প্রকল্পের পরবর্তী ধাপগুলো মুখে বলে দিচ্ছি।"
                ),
            }.get(
                lang,
                "The SMS attempt for this action plan failed, so I will read the application steps aloud instead."
                if same_plan
                else "An earlier SMS attempt during this call failed, so I cannot send another SMS on this call. "
                "Here are the application steps for this scheme by voice instead.",
            )

        if session.send_state == SendState.CLAIMED:
            return {
                Language.HI: (
                    "इस कार्य-योजना के लिए एसएमएस अनुरोध पहले से प्रक्रिया में है। मैं आपको अगले कदम बोलकर भी बता रहा हूँ।"
                    if same_plan
                    else "इस कॉल पर एक एसएमएस अनुरोध पहले से प्रक्रिया में है, इसलिए मैं अभी दूसरा एसएमएस नहीं भेज सकता। मैं आपको इस योजना के अगले कदम बोलकर बता रहा हूँ।"
                ),
                Language.BN: (
                    "এই কর্মপরিকল্পনার জন্য একটি এসএমএস অনুরোধ ইতিমধ্যেই প্রক্রিয়াধীন রয়েছে। আমি আপনাকে পরবর্তী ধাপগুলো মুখেও বলে দিচ্ছি।"
                    if same_plan
                    else "এই কলে একটি এসএমএস অনুরোধ ইতিমধ্যেই প্রক্রিয়াধীন রয়েছে, তাই আমি এখন আরেকটি এসএমএস পাঠাতে পারছি না। আমি আপনাকে এই প্রকল্পের পরবর্তী ধাপগুলো মুখে বলে দিচ্ছি।"
                ),
            }.get(
                lang,
                "An SMS request for this action plan is already in progress. Here are the application steps by voice as well."
                if same_plan
                else "An SMS request is already in progress on this call, so I cannot send another SMS right now. "
                "Here are the application steps for this scheme by voice instead.",
            )

        return {
            Language.HI: (
                "इस कार्य-योजना के लिए एसएमएस पहले ही भेजा जा चुका है। मैं आपको अगले कदम बोलकर भी बता रहा हूँ।"
                if same_plan
                else "इस कॉल पर पहले की योजना के लिए एसएमएस भेजा जा चुका है, इसलिए मैं इस योजना के लिए दूसरा एसएमएस नहीं भेज सकता। मैं आपको इसके अगले कदम बोलकर बता रहा हूँ।"
            ),
            Language.BN: (
                "এই কর্মপরিকল্পনার জন্য ইতিমধ্যেই এসএমএস পাঠানো হয়েছে। আমি আপনাকে পরবর্তী ধাপগুলো মুখেও বলে দিচ্ছি।"
                if same_plan
                else "এই কলে আগের একটি পরিকল্পনার জন্য ইতিমধ্যেই এসএমএস পাঠানো হয়েছে, তাই আমি এই প্রকল্পের জন্য আরেকটি এসএমএস পাঠাতে পারছি না। আমি আপনাকে আবেদনের ধাপগুলো মুখে বলে দিচ্ছি।"
            ),
        }.get(
            lang,
            "An SMS for this action plan has already been sent on this call. Here are the application steps by voice as well."
            if same_plan
            else "An SMS was already sent for an earlier scheme on this call, so I cannot send another SMS for this scheme. "
            "Here are the application steps by voice instead.",
        )

    def _current_pending_field(self, session: SessionState) -> Optional[str]:
        for scheme_id in session.candidate_scheme_ids:
            assessment = session.assessments.get(scheme_id)
            if (
                assessment
                and assessment.verdict == "more_information_needed"
                and assessment.missing_fields
            ):
                return assessment.missing_fields[0]
        return None

    def _build_output(
        self,
        session: SessionState,
        text: str,
        *,
        proposed_action: str = "none",
        plan_revision: Optional[str] = None,
    ) -> TurnOutput:
        safe_text = text
        if contains_prohibited_request(safe_text):
            safe_text = (
                "I cannot ask for sensitive personal numbers. "
                "Let us continue with only basic eligibility details."
            )

        session.history.append(
            ConversationMessage(
                role="assistant",
                text=safe_text,
                turn_id=session.turn_id,
            )
        )
        return TurnOutput(
            turn_id=session.turn_id,
            profile_revision=session.profile.revision,
            chunks=[
                ReplyChunk(
                    text=safe_text,
                    turn_id=session.turn_id,
                    last=True,
                    interruptible=True,
                )
            ],
            proposed_action=proposed_action,  # type: ignore[arg-type]
            plan_revision=plan_revision,
        )

    def handle_turn(self, session: SessionState, utterance: str) -> TurnOutput:
        """Shared M1 <-> M2 contract: process one completed caller utterance."""
        session.turn_id += 1
        session.last_activity = datetime.now(timezone.utc)
        session.history.append(
            ConversationMessage(
                role="caller",
                text=utterance,
                turn_id=session.turn_id,
            )
        )

        pending_field = self._current_pending_field(session)
        interp = self._provider.interpret_turn(
            utterance=utterance,
            stage=session.stage,
            language=session.language,
            known_slots=session.profile.confirmed_values(),
            pending_field=pending_field,
        )

        if interp.language is not None:
            session.language = interp.language

        # Apply only schema-allowed slots; track whether any confirmed slot changed
        slot_changed = False
        for field, value in interp.extracted_slots.items():
            if field not in ALLOWED_FIELDS:
                continue
            changed = session.profile.set_slot(
                field,
                value,
                status=SlotStatus.CONFIRMED,
                raw_utterance=utterance,
            )
            if changed:
                slot_changed = True

        if slot_changed:
            session.invalidate_on_profile_change()

        # 1. Explicit hangup / goodbye
        if interp.intent == "goodbye":
            session.stage = DialogueStage.CLOSED
            goodbye_reply = {
                Language.HI: "हक मेरा एआई को कॉल करने के लिए धन्यवाद। नमस्ते।",
                Language.BN: "হক মেরা এআই-এ কল করার জন্য ধন্যবাদ। বিদায়।",
            }.get(
                session.language,
                "Thank you for calling Haq Mera AI. Goodbye.",
            )
            return self._build_output(
                session,
                goodbye_reply,
                proposed_action="end_call",
            )

        # 2. Consent resolution (only when no profile correction invalidated the plan)
        if session.stage == DialogueStage.CONFIRMING_SMS and not slot_changed:
            if interp.intent == "consent_yes" and session.action_plan is not None:
                plan = session.action_plan
                if session.send_state != SendState.NOT_SENT:
                    session.stage = DialogueStage.EXPLAINING
                    notice = self._sms_unavailable_notice(session, plan)
                    spoken = format_spoken_plan(plan, session.language)
                    return self._build_output(
                        session,
                        f"{notice}\n{spoken}",
                        plan_revision=plan.plan_revision,
                    )

                session.consent_state = ConsentState.GRANTED
                session.consented_plan_revision = plan.plan_revision
                if session.can_dispatch_sms():
                    reply = build_consent_response(
                        session,
                        expected_profile_revision=session.profile.revision,
                        expected_plan_revision=plan.plan_revision,
                    )
                    return self._build_output(
                        session,
                        reply,
                        proposed_action="send_sms",
                        plan_revision=plan.plan_revision,
                    )

                session.stage = DialogueStage.EXPLAINING
                unverified_intro = {
                    Language.HI: "इस नंबर के सत्यापित न होने के कारण मैं अभी एसएमएस नहीं भेज सकता। मैं आपको अगले कदम बोलकर बता देता हूँ।",
                    Language.BN: "এই নম্বরটি যাচাই না থাকায় আমি এখন এসএমএস পাঠাতে পারছি না। আমি আপনাকে পরবর্তী ধাপগুলো মুখে বলে দিচ্ছি।",
                }.get(
                    session.language,
                    "I cannot send an SMS right now because this phone number is not verified for delivery. "
                    "Here are the application steps by voice instead.",
                )
                spoken = format_spoken_plan(plan, session.language)
                return self._build_output(session, f"{unverified_intro}\n{spoken}")

            if interp.intent == "consent_no":
                session.consent_state = ConsentState.DECLINED
                session.consented_plan_revision = None
                session.stage = DialogueStage.EXPLAINING
                if session.action_plan is not None:
                    reply = build_consent_response(
                        session,
                        expected_profile_revision=session.profile.revision,
                        expected_plan_revision=session.action_plan.plan_revision,
                    )
                    return self._build_output(session, reply)
                no_sms_reply = {
                    Language.HI: "कोई बात नहीं, मैं एसएमएस नहीं भेजूँगा। यदि आप चाहें तो मैं चरण दोहरा सकता हूँ या किसी अन्य योजना की जाँच कर सकता हूँ।",
                    Language.BN: "কোনো সমস্যা নেই, আমি এসএমএস পাঠাব না। আপনি চাইলে আমি ধাপগুলো আবার বলতে পারি বা অন্য কোনো প্রকল্প যাচাই করতে পারি।",
                }.get(
                    session.language,
                    "No problem, I will not send an SMS. "
                    "Let me know if you want me to repeat the steps or check another scheme.",
                )
                return self._build_output(session, no_sms_reply)

        # 2a. Explicit language-only switch without a new query or slot change
        if interp.intent == "switch_language" and not slot_changed:
            if session.stage == DialogueStage.CONFIRMING_SMS and session.action_plan is not None:
                switch_sms_reply = {
                    Language.HI: "ठीक है, हम हिंदी में बात करेंगे। क्या आप चाहेंगे कि मैं इस योजना के दस्तावेज़ और अगले कदम एसएमएस से भेज दूँ?",
                    Language.BN: "ঠিক আছে, আমরা বাংলায় কথা বলব। আপনি কি চান যে আমি এই প্রকল্পের নথিপত্র এবং পরবর্তী ধাপগুলো এসএমএস-এ পাঠাই?",
                }.get(
                    session.language,
                    "Sure, I will continue in English. Would you like me to send the document checklist and next steps by SMS?",
                )
                return self._build_output(
                    session,
                    switch_sms_reply,
                    plan_revision=session.action_plan.plan_revision,
                )
            switch_reply = {
                Language.HI: "ठीक है, हम हिंदी में बात करेंगे। आप किस सरकारी योजना या लाभ के बारे में जानना चाहते हैं?",
                Language.BN: "ঠিক আছে, আমরা বাংলায় কথা বলব। আপনি কোন সরকারি প্রকল্প বা সুবিধা সম্পর্কে জানতে চান?",
            }.get(
                session.language,
                "Sure, I will continue in English. Which government scheme or benefit would you like to check?",
            )
            return self._build_output(session, switch_reply)

        # 2b. Caller asks to read/repeat application steps aloud (without re-running discovery)
        if interp.intent == "repeat_steps" and not slot_changed:
            if session.action_plan is not None and session.action_plan.actionable_schemes:
                session.stage = DialogueStage.EXPLAINING
                return self._build_output(
                    session,
                    format_spoken_plan(session.action_plan, session.language),
                    plan_revision=session.action_plan.plan_revision,
                )
            no_plan_reply = {
                Language.HI: "अभी दोहराने के लिए कोई सक्रिय कार्य-योजना उपलब्ध नहीं है। कृपया बताएं कि आप किस योजना की जाँच करना चाहते हैं।",
                Language.BN: "এই মুহূর্তে শোনানোর মতো কোনো সক্রিয় কর্মপরিকল্পনা নেই। আপনি কোন প্রকল্পটি যাচাই করতে চান তা বলুন।",
            }.get(
                session.language,
                "There is no active application plan to read aloud yet. Please tell me which scheme you would like to check.",
            )
            return self._build_output(session, no_plan_reply)

        # 3. Caller does not know / skips a pending criterion
        if interp.intent == "unknown_answer" and pending_field is not None:
            session.profile.set_slot(
                pending_field,
                None,
                status=SlotStatus.UNKNOWN,
                raw_utterance=utterance,
            )
            readable = pending_field.replace("_", " ")
            return self._build_output(
                session,
                f"That is completely fine. Without confirming your {readable}, "
                f"I cannot complete this eligibility check yet. {PRELIMINARY_DISCLAIMER}",
            )

        # 4. Scheme discovery if no active shortlist or explicit new search
        if not session.candidate_scheme_ids or (
            interp.intent == "search" and interp.search_query and not slot_changed
        ):
            query = interp.search_query or utterance
            confirmed = session.profile.confirmed_values()
            filters = {}
            if "state" in confirmed:
                filters["jurisdiction"] = confirmed["state"]

            search_res = self._toolkit.search_schemes(query, filters=filters or None)
            if not search_res.ok or search_res.needs_clarification or not search_res.candidates:
                session.stage = DialogueStage.DISCOVERY
                return self._build_output(
                    session,
                    "I could not find a matching scheme in our curated registry. "
                    "Our coverage is limited to verified schemes—could you describe the benefit type, such as a scholarship or livelihood support?",
                )

            session.intent = query
            session.candidate_scheme_ids = [c.scheme_id for c in search_res.candidates]

        # 5. Deterministic evaluation against M3
        assessments = []
        for scheme_id in session.candidate_scheme_ids:
            res = self._toolkit.evaluate(scheme_id, session.profile)
            session.assessments[scheme_id] = res
            assessments.append(res)

        plan = self._toolkit.build_plan(assessments)

        # 6a. Actionable match -> explain & either ask SMS consent or read plan aloud if SMS is unavailable
        if plan.actionable_schemes:
            session.action_plan = plan
            lang_code = session.language.value.split("-")[0]
            benefits_summary = self._toolkit.scheme_benefits_summary(
                plan.actionable_schemes[0].scheme_id,
                lang_code,
            )
            if session.send_state != SendState.NOT_SENT:
                session.stage = DialogueStage.EXPLAINING
                summary = render_eligible_summary(
                    plan,
                    session.language,
                    benefits_summary=benefits_summary,
                    include_sms_prompt=False,
                )
                notice = self._sms_unavailable_notice(session, plan)
                spoken = format_spoken_plan(plan, session.language)
                return self._build_output(
                    session,
                    f"{summary}\n{notice}\n{spoken}",
                    plan_revision=plan.plan_revision,
                )

            session.stage = DialogueStage.CONFIRMING_SMS
            session.consent_state = ConsentState.PENDING
            session.consented_plan_revision = None
            return self._build_output(
                session,
                render_eligible_summary(
                    plan,
                    session.language,
                    benefits_summary=benefits_summary,
                ),
                plan_revision=plan.plan_revision,
            )

        # 6b. Missing required criterion -> ask one deterministic question
        next_field = self._current_pending_field(session)
        if next_field is not None:
            session.stage = DialogueStage.COLLECTING
            prefix = "I have updated your details. " if slot_changed else ""
            return self._build_output(
                session,
                f"{prefix}{question_for_field(next_field, session.language)}",
            )

        # 6c. Ineligible across candidates
        ineligible = [a for a in assessments if a.verdict == "appears_ineligible"]
        if ineligible:
            session.stage = DialogueStage.EXPLAINING
            session.action_plan = None
            lang_code = session.language.value.split("-")[0]
            names = {
                a.scheme_id: self._toolkit.scheme_display_name(a.scheme_id, lang_code)
                for a in ineligible
                if a.scheme_id
            }
            prefix = "I have updated your details. " if slot_changed else ""
            return self._build_output(
                session,
                f"{prefix}{render_ineligible_summary(ineligible, names, session.language)}",
            )

        # 6d. Undetermined (e.g., unverified scheme rules)
        session.stage = DialogueStage.EXPLAINING
        return self._build_output(
            session,
            "I cannot determine eligibility for this scheme yet because verified rules are unavailable. "
            f"{PRELIMINARY_DISCLAIMER}",
        )


def handle_turn(
    session: SessionState,
    utterance: str,
    *,
    toolkit: AgentToolkit,
    provider: LLMProvider,
) -> TurnOutput:
    """Module-level convenience wrapper matching Section 8 shared contract."""
    return DialogueController(toolkit=toolkit, provider=provider).handle_turn(
        session, utterance
    )