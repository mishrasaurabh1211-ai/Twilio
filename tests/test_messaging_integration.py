from unittest.mock import Mock

import pytest

from app.contracts import ActionPlanResult, ConsentState, Language, SendState, SessionState
from app.messaging.dispatcher import send_plan
from app.messaging.delivery import TwilioDeliveryTracker
from app.messaging.service import TwilioSMSService
from app.messaging.receipts import SMSReceiptStore
from app.messaging.tracking import refresh_delivery_status
from app.messaging.fallback import (
    build_consent_response, build_dispatch_response,
    build_delivery_response, get_status_text,
)

SID = 'SM' + 'a' * 32
RECIPIENT = '+15005550006'


@pytest.fixture
def plan():
    return ActionPlanResult.model_validate({
        'ok': True, 'plan_revision': 'synthetic_revision',
        'disclaimer': 'Preliminary guidance only; not an official government approval.',
        'actionable_schemes': [{
            'scheme_id': 'synthetic_scheme', 'rule_version': '1.0',
            'localized_names': {'en': 'Example Scheme', 'hi': 'उदाहरण योजना', 'bn': 'উদাহরণ প্রকল্প'},
            'application_status': 'rolling',
            'application_link': 'https://example.gov.in/',
            'documents': {'mandatory': ['Income Certificate'], 'optional': []},
            'offline_steps': [], 'sources': [],
        }],
    })


@pytest.fixture
def session(plan):
    return SessionState(call_id='synthetic_call', action_plan=plan,
                        recipient_verified=True, consent_state=ConsentState.PENDING)


@pytest.fixture
def service():
    client = Mock()
    client.messages.create.return_value = Mock(sid=SID, status='queued', error_code=None)
    return TwilioSMSService('test_account', 'test_token', RECIPIENT, client=client)


@pytest.fixture
def tracker():
    tracker = Mock(spec=TwilioDeliveryTracker)
    tracker.fetch_status.return_value = dict(ok=True, message_sid=SID, status='delivered', error_code=None)
    return tracker


@pytest.fixture
def store():
    return SMSReceiptStore()


def grant(session, plan):
    session.consent_state = ConsentState.GRANTED
    session.consented_plan_revision = plan.plan_revision


def revisions(session, plan):
    return dict(expected_profile_revision=session.profile.revision,
                expected_plan_revision=plan.plan_revision)


def submit(session, plan, service, store, limit=10):
    return send_plan(session, plan, recipient=RECIPIENT, service=service,
                     receipt_store=store, max_segments=limit)


@pytest.mark.parametrize('language', list(Language))
@pytest.mark.parametrize('status,state,key', [
    ('queued', SendState.SENT, 'delivery_pending'),
    ('delivered', SendState.DELIVERED, 'delivery_confirmed'),
    ('undelivered', SendState.FAILED, 'delivery_failed'),
])
def test_lifecycle(session, plan, service, store, tracker, language, status, state, key):
    session.language = language
    grant(session, plan)
    rev = revisions(session, plan)
    result = submit(session, plan, service, store)
    assert result.ok and session.send_state == SendState.SENT
    assert build_dispatch_response(session, result, **rev) == get_status_text('delivery_pending', language)
    assert store.get_by_call(session.call_id).message_sid == SID
    tracker.fetch_status.return_value['status'] = status
    delivery = refresh_delivery_status(session, tracker=tracker, receipt_store=store)
    assert delivery['ok'] and session.send_state == state
    text = build_delivery_response(session, delivery, **rev)
    assert text.startswith(get_status_text(key, language))
    if state == SendState.FAILED:
        assert 'Income Certificate' in text
    assert not submit(session, plan, service, store).ok
    service.client.messages.create.assert_called_once()
    tracker.fetch_status.assert_called_once_with(SID)


@pytest.mark.parametrize('language', list(Language))
def test_declined(session, plan, service, store, language):
    session.language = language
    session.consent_state = ConsentState.DECLINED
    assert not submit(session, plan, service, store).ok
    text = build_consent_response(session, **revisions(session, plan))
    assert text.startswith(get_status_text('consent_declined', language))
    assert 'Income Certificate' in text
    assert store.count() == 0
    service.client.messages.create.assert_not_called()


@pytest.mark.parametrize('reason,key', [('recipient', 'recipient_not_verified'), ('budget', 'segment_limit_exceeded')])
def test_blocked(session, plan, service, store, reason, key):
    grant(session, plan)
    if reason == 'recipient':
        session.recipient_verified = False
    result = submit(session, plan, service, store, limit=1 if reason == 'budget' else 10)
    assert not result.ok and session.send_state == SendState.NOT_SENT
    text = build_dispatch_response(session, result, **revisions(session, plan))
    assert text.startswith(get_status_text(key))
    assert 'Income Certificate' in text
    service.client.messages.create.assert_not_called()


def test_uncertain_submission(session, plan, service, store):
    grant(session, plan)
    service.client.messages.create.side_effect = TimeoutError()
    result = submit(session, plan, service, store)
    assert not result.ok and session.send_state == SendState.CLAIMED
    text = build_dispatch_response(session, result, **revisions(session, plan))
    assert text.startswith(get_status_text('submission_uncertain'))
    assert 'Income Certificate' in text
    assert not submit(session, plan, service, store).ok
    service.client.messages.create.assert_called_once()


def test_stale_reply(session, plan, service, store):
    grant(session, plan)
    rev = revisions(session, plan)
    result = submit(session, plan, service, store)
    assert result.ok
    session.invalidate_on_profile_change()
    assert build_dispatch_response(session, result, **rev) == get_status_text('plan_unavailable')


def test_failed_lookup(session, plan, service, store, tracker):
    grant(session, plan)
    assert submit(session, plan, service, store).ok
    tracker.fetch_status.return_value = dict(ok=False, error_code='STATUS_FETCH_FAILED')
    result = refresh_delivery_status(session, tracker=tracker, receipt_store=store)
    assert session.send_state == SendState.SENT
    text = build_delivery_response(session, result, **revisions(session, plan))
    assert text.startswith(get_status_text('status_fetch_failed'))
    assert 'Income Certificate' in text
