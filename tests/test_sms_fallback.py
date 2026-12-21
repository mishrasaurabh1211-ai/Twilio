from datetime import date
import runpy
from pathlib import Path

import pytest

from app.contracts import Language, ConsentState, SendState, SendPlanResult, SessionState
from app.messaging import fallback as f


@pytest.fixture
def plan():
    return runpy.run_path(str(Path(__file__).with_name('test_sms_formatter.py')))['create_sample_plan']()


@pytest.fixture
def session(plan):
    return SessionState(call_id='fallback_test', action_plan=plan)


def revisions(plan):
    return dict(expected_profile_revision=0, expected_plan_revision=plan.plan_revision)


@pytest.mark.parametrize('key', sorted(f.STATUS_MESSAGES))
@pytest.mark.parametrize('language', list(Language))
def test_translation(key, language):
    text = f.get_status_text(key, language)
    assert text.strip()
    assert '\ufffd' not in text


@pytest.mark.parametrize('state,key', [
    (ConsentState.NOT_ASKED, 'consent_required'),
    (ConsentState.PENDING, 'consent_required'),
    (ConsentState.GRANTED, 'consent_granted'),
    (ConsentState.DECLINED, 'consent_declined'),
    (ConsentState.INVALIDATED, 'consent_invalidated'),
])
@pytest.mark.parametrize('language', list(Language))
def test_consent(state, key, language):
    assert f.get_consent_message(state, language) == f.STATUS_MESSAGES[key][language]


@pytest.mark.parametrize('code,key', sorted(f.DISPATCH_ERROR_MESSAGES.items()))
def test_dispatch_errors(code, key):
    result = SendPlanResult(ok=False, send_state=SendState.NOT_SENT, error_code=code)
    assert f.get_sms_status_message(result) == f.get_status_text(key)


@pytest.mark.parametrize('ok,state,error,key', [
    (True, SendState.SENT, None, 'delivery_pending'),
    (True, SendState.DELIVERED, None, 'delivery_confirmed'),
    (True, SendState.DELIVERED, 'ERROR', 'unexpected_error'),
    (False, SendState.FAILED, '30007', 'submission_failed'),
    (False, SendState.CLAIMED, None, 'submission_uncertain'),
    (False, SendState.DELIVERED, None, 'unexpected_error'),
])
def test_dispatch_status(ok, state, error, key):
    result = SendPlanResult(ok=ok, send_state=state, error_code=error)
    assert f.get_sms_status_message(result) == f.get_status_text(key)


@pytest.mark.parametrize('ok,state,error,key', [
    (True, SendState.SENT, None, 'delivery_pending'),
    (True, SendState.DELIVERED, None, 'delivery_confirmed'),
    (True, SendState.FAILED, None, 'delivery_failed'),
    (True, SendState.CLAIMED, None, 'submission_uncertain'),
    (False, SendState.DELIVERED, 'STATUS_FETCH_FAILED', 'status_fetch_failed'),
    (True, SendState.DELIVERED, 'ERROR', 'status_fetch_failed'),
    (False, SendState.NOT_SENT, 'SMS_NOT_SUBMITTED', 'sms_not_submitted'),
])
def test_delivery_status(ok, state, error, key):
    assert f.get_delivery_status_message(dict(ok=ok, send_state=state, error_code=error)) == f.get_status_text(key)


@pytest.mark.parametrize('language,expected', [(Language.EN, '31 January 2027'), (Language.HI, '31 जनवरी 2027'), (Language.BN, '31 জানুয়ারি 2027')])
def test_deadline(language, expected):
    assert f.format_spoken_deadline('2027-01-31', language) == expected


@pytest.mark.parametrize('value', ['2027-02-30', 'Not announced', '31/01/2027'])
def test_unparsed_deadline(value):
    assert f.format_spoken_deadline(value) == value


@pytest.mark.parametrize('language', list(Language))
@pytest.mark.parametrize('status', ['open', 'rolling', 'closed', 'unknown'])
def test_spoken_plan(plan, language, status):
    scheme = plan.actionable_schemes[0]
    scheme.application_status = status
    before = plan.model_dump()
    text = f.format_spoken_plan(plan, language, as_of=date(2026, 12, 21))
    labels = f.SPOKEN_LABELS[language]
    assert scheme.localized_names[labels['code']] in text
    assert labels[status] in text
    assert labels['disclaimer'] in text
    assert 'Aadhaar Card' in text
    assert 'example.gov.in' in text
    assert 'https://' not in text
    assert ('Submit required documents.' in text) == (status in {'open', 'rolling'})
    assert plan.model_dump() == before


def test_missing_fields(plan):
    scheme = plan.actionable_schemes[0]
    scheme.localized_names = {'en': 'English name'}
    scheme.deadline = None
    scheme.application_link = None
    text = f.format_spoken_plan(plan, Language.BN)
    assert 'English name' in text
    assert f.SPOKEN_LABELS[Language.BN]['deadline'] not in text
    assert 'example.gov.in' not in text


def test_empty_plan(plan):
    plan.actionable_schemes = []
    assert f.get_status_text('no_actionable_schemes') in f.format_spoken_plan(plan)


def test_unsuccessful_plan(plan):
    plan.ok = False
    assert f.format_spoken_plan(plan) == f.get_status_text('plan_unavailable')


def test_custom_disclaimer(plan):
    plan.disclaimer = 'Additional caution.'
    assert plan.disclaimer in f.format_spoken_plan(plan)


def test_declined_consent(session, plan):
    session.consent_state = ConsentState.DECLINED
    before = session.model_dump()
    text = f.build_consent_response(session, **revisions(plan))
    assert f.get_status_text('consent_declined') in text
    assert 'Example Scholarship' in text
    assert session.model_dump() == before


@pytest.mark.parametrize('state', [ConsentState.PENDING, ConsentState.GRANTED, ConsentState.INVALIDATED])
def test_other_consent(session, plan, state):
    session.consent_state = state
    assert f.build_consent_response(session, **revisions(plan)) == f.get_consent_message(state)


@pytest.mark.parametrize('ok,state,error,include,has_plan', [
    (True, SendState.SENT, None, False, False),
    (True, SendState.DELIVERED, None, False, False),
    (True, SendState.DELIVERED, None, True, True),
    (False, SendState.FAILED, 'SMS_FAILED', False, True),
    (False, SendState.CLAIMED, 'SUBMISSION_UNCERTAIN', False, True),
    (False, SendState.SENT, 'ALREADY_CLAIMED_OR_SENT', False, False),
])
def test_dispatch_orchestration(session, plan, ok, state, error, include, has_plan):
    session.send_state = state
    result = SendPlanResult(ok=ok, send_state=state, error_code=error, plan_revision=plan.plan_revision)
    before = session.model_dump()
    text = f.build_dispatch_response(session, result, include_spoken_plan=include, **revisions(plan))
    assert text.startswith(f.get_sms_status_message(result))
    assert ('Example Scholarship' in text) == has_plan
    assert session.model_dump() == before


@pytest.mark.parametrize('mismatch', ['profile', 'plan', 'result', 'state'])
def test_stale_dispatch(session, plan, mismatch):
    session.send_state = SendState.DELIVERED
    result = SendPlanResult(ok=True, send_state=SendState.DELIVERED, plan_revision=plan.plan_revision)
    expected = revisions(plan)
    if mismatch == 'profile':
        session.invalidate_on_profile_change()
    elif mismatch == 'plan':
        expected['expected_plan_revision'] = 'old'
    elif mismatch == 'result':
        result.plan_revision = 'old'
    else:
        session.send_state = SendState.SENT
    assert f.build_dispatch_response(session, result, **expected) == f.get_status_text('plan_unavailable')


@pytest.mark.parametrize('ok,state,revision,include,key,has_plan', [
    (True, SendState.DELIVERED, 'current', False, 'delivery_confirmed', False),
    (True, SendState.DELIVERED, 'current', True, 'delivery_confirmed', True),
    (True, SendState.FAILED, 'current', False, 'delivery_failed', True),
    (False, SendState.SENT, None, False, 'status_fetch_failed', True),
    (True, SendState.DELIVERED, None, False, 'status_fetch_failed', True),
    (True, SendState.DELIVERED, 'old', False, 'plan_unavailable', False),
])
def test_delivery_orchestration(session, plan, ok, state, revision, include, key, has_plan):
    session.send_state = state
    result = dict(ok=ok, send_state=state, plan_revision=plan.plan_revision if revision == 'current' else revision)
    before = session.model_dump()
    text = f.build_delivery_response(session, result, include_spoken_plan=include, **revisions(plan))
    assert text.startswith(f.get_status_text(key))
    assert ('Example Scholarship' in text) == has_plan
    assert session.model_dump() == before


def test_invalid_language():
    with pytest.raises(ValueError):
        f.get_status_text('delivery_confirmed', 'fr-FR')


def test_unknown_message():
    with pytest.raises(ValueError):
        f.get_status_text('unknown_key')


@pytest.mark.parametrize("language", list(Language))
@pytest.mark.parametrize("deadline,condition", [("2026-12-20", "expired"), ("2027-02-30", "invalid"), ("20270131", "invalid")])
def test_unsafe_deadline(plan, language, deadline, condition):
    plan.actionable_schemes[0].deadline = deadline
    text = f.format_spoken_plan(plan, language, as_of=date(2026, 12, 21))
    assert f.SAFETY[language][condition] in text
    assert "Submit required documents." not in text


def test_deadline_today(plan):
    plan.actionable_schemes[0].deadline = "2026-12-21"
    assert "Submit required documents." in f.format_spoken_plan(plan, as_of=date(2026, 12, 21))


@pytest.mark.parametrize("state,error", [(SendState.CLAIMED, None), (SendState.DELIVERED, "ERROR"), (SendState.NOT_SENT, None)])
def test_contradictory_dispatch(session, plan, state, error):
    session.send_state = state
    result = SendPlanResult(ok=True, send_state=state, error_code=error, plan_revision=plan.plan_revision)
    text = f.build_dispatch_response(session, result, **revisions(plan))
    assert f.get_status_text("delivery_confirmed") not in text
    assert "Example Scholarship" in text


def test_invalidated_success(session, plan):
    session.consent_state = ConsentState.INVALIDATED
    session.send_state = SendState.DELIVERED
    result = SendPlanResult(ok=True, send_state=SendState.DELIVERED, plan_revision=plan.plan_revision)
    assert f.build_dispatch_response(session, result, **revisions(plan)) == f.get_status_text("consent_invalidated")


@pytest.mark.parametrize("state,error", [(SendState.DELIVERED, "ERROR"), (SendState.NOT_SENT, None)])
def test_contradictory_delivery(session, plan, state, error):
    session.send_state = state
    result = dict(ok=True, send_state=state, error_code=error, plan_revision=plan.plan_revision)
    text = f.build_delivery_response(session, result, **revisions(plan))
    assert text.startswith(f.get_status_text("status_fetch_failed"))
    assert "Example Scholarship" in text
