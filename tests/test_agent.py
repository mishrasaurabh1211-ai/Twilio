from app.agent.controller import DialogueController
from app.agent.provider import MockLLMProvider
from app.agent.tools import AgentToolkit
from app.contracts import ConsentState, DialogueStage, Language, SendState, SessionState
from app.knowledge.loader import load_registry
from app.prompts.policy import contains_prohibited_request


def _make_controller() -> DialogueController:
    registry = load_registry(allow_test_only=True)
    toolkit = AgentToolkit(registry, allow_test_only=True)
    return DialogueController(toolkit=toolkit, provider=MockLLMProvider())


def test_dialogue_happy_path_and_consented_sms():
    ctrl = _make_controller()
    session = SessionState(call_id="CA-test-001", recipient_verified=True)

    # 1. Discover scheme -> asks first missing field (age)
    t1 = ctrl.handle_turn(session, "I am looking for a student grant")
    assert session.candidate_scheme_ids[0] == "demo_scheme_v1"
    assert session.stage == DialogueStage.COLLECTING
    assert "age" in t1.chunks[0].text.lower()
    assert t1.proposed_action == "none"

    # 2. Provide age -> asks next missing field (student)
    t2 = ctrl.handle_turn(session, "I am 20 years old")
    assert session.profile.confirmed_values() == {"age": 20}
    assert "student" in t2.chunks[0].text.lower()
    assert t2.proposed_action == "none"

    # 3. Confirm student -> potentially eligible, asks for explicit SMS consent
    t3 = ctrl.handle_turn(session, "Yes, I am a student")
    assert session.assessments["demo_scheme_v1"].verdict == "potentially_eligible"
    assert session.action_plan is not None
    assert len(session.action_plan.plan_revision) == 12
    assert session.stage == DialogueStage.CONFIRMING_SMS
    assert session.consent_state == ConsentState.PENDING
    assert "preliminary" in t3.chunks[0].text.lower()
    assert t3.proposed_action == "none"

    # 4. Grant consent -> proposes SMS dispatch bound to exact plan_revision
    t4 = ctrl.handle_turn(session, "Yes, please send the SMS")
    assert session.consent_state == ConsentState.GRANTED
    assert session.consented_plan_revision == session.action_plan.plan_revision
    assert session.can_dispatch_sms() is True
    assert t4.proposed_action == "send_sms"
    assert t4.plan_revision == session.action_plan.plan_revision


def test_dialogue_correction_invalidates_assessment_and_consent():
    ctrl = _make_controller()
    session = SessionState(call_id="CA-test-002", recipient_verified=True)

    ctrl.handle_turn(session, "I need a student grant")
    ctrl.handle_turn(session, "I am 20 years old")
    ctrl.handle_turn(session, "Yes, I am a student")
    t_consent = ctrl.handle_turn(session, "Yes, send it")
    assert t_consent.proposed_action == "send_sms"
    assert session.profile.revision == 0

    # Caller corrects age below eligibility threshold -> must invalidate plan & consent
    t_corr = ctrl.handle_turn(session, "Actually, sorry, I am 17 years old")
    assert session.profile.revision == 1
    assert session.profile.confirmed_values()["age"] == 17
    assert session.assessments["demo_scheme_v1"].verdict == "appears_ineligible"
    assert session.action_plan is None
    assert session.consent_state == ConsentState.INVALIDATED
    assert session.consented_plan_revision is None
    assert session.can_dispatch_sms() is False
    assert t_corr.proposed_action == "none"
    assert "ineligible" in t_corr.chunks[0].text.lower()


def test_dialogue_no_match_and_unknown_never_invents_facts():
    ctrl = _make_controller()
    session = SessionState(call_id="CA-test-003", recipient_verified=True)

    # 1. Out-of-coverage request -> honest fallback, no invented scheme
    t_miss = ctrl.handle_turn(session, "I want a lunar farming subsidy")
    assert session.candidate_scheme_ids == []
    assert session.action_plan is None
    assert t_miss.proposed_action == "none"
    assert "curated registry" in t_miss.chunks[0].text.lower()

    # 2. Valid scheme, caller answers age but does not know student criterion -> stays unknown
    ctrl.handle_turn(session, "Actually, check student grant")
    ctrl.handle_turn(session, "20")
    t_unk = ctrl.handle_turn(session, "I don't know")
    assert session.assessments["demo_scheme_v1"].verdict == "more_information_needed"
    assert session.action_plan is None
    assert t_unk.proposed_action == "none"
    assert "cannot complete" in t_unk.chunks[0].text.lower()


def test_prohibited_pii_guardrail():
    assert contains_prohibited_request("Please tell me your Aadhaar number.") is True
    assert contains_prohibited_request("Share your bank account number and OTP.") is True
    assert contains_prohibited_request("What is your age in years?") is False


def test_eligible_summary_uses_localized_benefits_summary_in_en_hi_bn():
    ctrl = _make_controller()
    registry = load_registry(allow_test_only=True)
    demo = registry["demo_scheme_v1"]

    for lang, code in ((Language.EN, "en"), (Language.HI, "hi"), (Language.BN, "bn")):
        session = SessionState(
            call_id=f"CA-loc-{code}",
            language=lang,
            recipient_verified=True,
        )
        ctrl.handle_turn(session, "student grant")
        ctrl.handle_turn(session, "20")
        turn = ctrl.handle_turn(session, "Yes, I am a student")

        expected_summary = demo.localized_benefits_summary[code]
        assert expected_summary in turn.chunks[0].text
        assert session.stage == DialogueStage.CONFIRMING_SMS
        assert turn.proposed_action == "none"


def test_declined_sms_consent_returns_spoken_action_plan():
    ctrl = _make_controller()
    session = SessionState(call_id="CA-decline-001", recipient_verified=True)

    ctrl.handle_turn(session, "I am looking for a student grant")
    ctrl.handle_turn(session, "20")
    ctrl.handle_turn(session, "Yes, I am a student")

    t_decline = ctrl.handle_turn(session, "No, do not send SMS")
    assert session.consent_state == ConsentState.DECLINED
    assert session.consented_plan_revision is None
    assert session.stage == DialogueStage.EXPLAINING
    assert t_decline.proposed_action == "none"
    # Declining SMS still delivers spoken application guidance from M4 fallback
    assert "Student ID card" in t_decline.chunks[0].text
    assert "Income certificate" in t_decline.chunks[0].text


def test_unverified_recipient_falls_back_to_spoken_action_plan():
    ctrl = _make_controller()
    session = SessionState(call_id="CA-unverified-001", recipient_verified=False)

    ctrl.handle_turn(session, "I am looking for a student grant")
    ctrl.handle_turn(session, "20")
    ctrl.handle_turn(session, "Yes, I am a student")

    t_yes = ctrl.handle_turn(session, "Yes, please send the SMS")
    assert session.can_dispatch_sms() is False
    assert session.stage == DialogueStage.EXPLAINING
    assert t_yes.proposed_action == "none"
    assert "not verified" in t_yes.chunks[0].text.lower()
    assert "Student ID card" in t_yes.chunks[0].text


def test_duplicate_sms_consent_does_not_repropose_send_sms():
    ctrl = _make_controller()
    session = SessionState(call_id="CA-dup-001", recipient_verified=True)

    ctrl.handle_turn(session, "I am looking for a student grant")
    ctrl.handle_turn(session, "20")
    ctrl.handle_turn(session, "Yes, I am a student")
    t_first = ctrl.handle_turn(session, "Yes, please send the SMS")
    assert t_first.proposed_action == "send_sms"

    # Simulate M1/M4 having claimed or submitted the SMS
    session.send_state = SendState.SENT
    t_second = ctrl.handle_turn(session, "Yes, send it again")
    assert t_second.proposed_action == "none"
    assert session.stage == DialogueStage.EXPLAINING


def test_prohibited_pii_guardrail_allows_legitimate_scheme_checklists():
    from app.messaging.fallback import format_spoken_plan

    registry = load_registry(allow_test_only=True)
    # Direct requests for sensitive identifiers must remain blocked
    assert contains_prohibited_request("Give me your IFSC code.") is True
    assert contains_prohibited_request("Please share your OTP.") is True
    assert contains_prohibited_request("What is your bank account number?") is True

    # Legitimate document checklists across all schemes must not trip the guardrail
    for scheme_id, rec in registry.items():
        docs_text = " ".join(rec.documents.mandatory + rec.documents.optional)
        assert contains_prohibited_request(docs_text) is False, f"False positive on {scheme_id}"

    # Verify spoken fallback for demo scheme passes guardrail cleanly
    ctrl = _make_controller()
    session = SessionState(call_id="CA-pii-check", recipient_verified=False)
    ctrl.handle_turn(session, "student grant")
    ctrl.handle_turn(session, "20")
    ctrl.handle_turn(session, "Yes, I am a student")
    spoken = format_spoken_plan(session.action_plan, Language.EN)
    assert contains_prohibited_request(spoken) is False
