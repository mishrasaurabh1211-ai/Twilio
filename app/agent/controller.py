from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from app.agent.provider import LLMProvider
from app.agent.tools import AgentToolkit
from app.contracts import (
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
            return self._build_output(
                session,
                "Thank you for calling Haq Mera AI. Goodbye.",
                proposed_action="end_call",
            )

        # 2. Consent resolution (only when no profile correction invalidated the plan)
        if session.stage == DialogueStage.CONFIRMING_SMS and not slot_changed:
            if interp.intent == "consent_yes" and session.action_plan is not None:
                plan = session.action_plan
                if session.send_state != SendState.NOT_SENT:
                    session.stage = DialogueStage.EXPLAINING
                    dup_reply = {
                        Language.HI: "इस कार्य-योजना के लिए एसएमएस अनुरोध पहले ही दर्ज किया जा चुका है। यदि आप चाहें तो मैं चरण बोलकर दोहरा सकता हूँ।",
                        Language.BN: "এই কর্মপরিকল্পনার জন্য এসএমএস অনুরোধ ইতিমধ্যেই নথিভুক্ত হয়েছে। আপনি চাইলে আমি ধাপগুলো মুখে বলে শোনাতে পারি।",
                    }.get(
                        session.language,
                        "An SMS request for this action plan has already been recorded. "
                        "Let me know if you would like me to read the steps aloud.",
                    )
                    return self._build_output(session, dup_reply)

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
                return self._build_output(
                    session,
                    "No problem, I will not send an SMS. "
                    "Let me know if you want me to repeat the steps or check another scheme.",
                )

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

        # 6a. Actionable match -> explain & ask explicit SMS consent
        if plan.actionable_schemes:
            session.action_plan = plan
            session.stage = DialogueStage.CONFIRMING_SMS
            session.consent_state = ConsentState.PENDING
            session.consented_plan_revision = None
            lang_code = session.language.value.split("-")[0]
            benefits_summary = self._toolkit.scheme_benefits_summary(
                plan.actionable_schemes[0].scheme_id,
                lang_code,
            )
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