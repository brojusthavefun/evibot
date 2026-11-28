"""Contract-only tests: no generated speech, recordings, ROS or cloud calls."""

from dataclasses import replace

import pytest

from src.robotclaw.voice_inquiry import (InspectionVoiceRequest, InspectionVoiceResult,
                                        InquiryScene, UnconfiguredVoiceInquiryPort)


def request():
    return InspectionVoiceRequest('inspection-001', 'T4', '您好，请问需要帮助吗？', scene=InquiryScene(
        'capture-001', '/home/wheeltec/evibot/results/frame.png', 'a'*64, 1795698000.0))


def test_inspection_question_and_exact_photo_reference_roundtrip():
    req = request()
    assert InspectionVoiceRequest.from_dict(req.to_dict()) == req
    assert req.to_dict()['scene']['capture_id'] == 'capture-001'


def test_reserved_port_returns_explicit_not_configured_without_fabricating_a_reply():
    req = request()
    result = UnconfiguredVoiceInquiryPort().inquire(req)
    payload = result.to_dict(req)
    assert payload['status'] == 'not_configured' and payload['help_state'] == 'unknown'
    assert payload['human_transcript'] is None and payload['transcript_confidence'] is None
    assert not payload['inspection_evidence']
    assert UnconfiguredVoiceInquiryPort().cancel(req.request_id) is False


@pytest.mark.parametrize('status', ['no_response', 'busy', 'cancelled', 'error', 'not_configured'])
def test_non_answer_states_cannot_be_promoted_to_a_confirmation(status):
    req = request()
    result = InspectionVoiceResult(req.request_id, req.item_id, status, help_state='declined_help')
    with pytest.raises(ValueError, match='cannot_supply_confirmation'):
        result.validate_for(req)


def test_result_cannot_be_reused_for_another_inspection_or_request():
    req = request()
    result = InspectionVoiceResult('stale-request', req.item_id, 'no_response')
    with pytest.raises(ValueError, match='does_not_match'):
        result.validate_for(req)


def test_unknown_answer_keeps_unknown_semantics_and_no_invented_confidence():
    req = request()
    result = InspectionVoiceResult(req.request_id, req.item_id, 'uncertain', human_transcript='我不知道')
    result.validate_for(req)
    assert result.help_state == 'unknown' and result.transcript_confidence is None


@pytest.mark.parametrize('change', [dict(timeout_s=float('nan')), dict(timeout_s=-1),
                                    dict(question=''), dict(request_id='bad\nID')])
def test_invalid_requests_are_rejected_before_dispatch(change):
    with pytest.raises(ValueError):
        replace(request(), **change).validate()


def test_help_request_is_human_answer_data_not_a_robot_action():
    req = request()
    result = InspectionVoiceResult(req.request_id, req.item_id, 'answered',
                                   human_transcript='请帮我叫一下同学', help_state='needs_help')
    payload = result.to_dict(req)
    assert payload['help_state'] == 'needs_help' and not payload['inspection_evidence']
    assert 'actions' not in payload and 'cmd_vel' not in payload
