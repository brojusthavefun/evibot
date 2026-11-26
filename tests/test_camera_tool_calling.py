"""Native Qwen function-call protocol, without cloud, camera, or robot devices."""

import base64
import json

import pytest

from scripts.audio_debug import omni_probe as omni
from scripts.audio_debug import wake_assistant as wake
from test_omni_probe import FakeSocket, event, init_events
from test_wake_assistant import VadFakeBridge, audits, result, trigger

PHOTO = b'\xff\xd8new-photo\xff\xd9'
PCM = b'\1\0'*3200
REPLY = b'\2\0'*200


def call(name='take_photo', call_id='opaque ID 01', arguments='{}'):
    return {'type': 'function_call', 'name': name, 'call_id': call_id, 'arguments': arguments}


def tool_round(payload=None, response_id='r1', status='completed', duplicate=False):
    payload = call() if payload is None else payload
    events = [event('response.created', response={'id': response_id}),
              event('response.function_call_arguments.delta', response_id=response_id,
                    call_id=payload['call_id'], delta='this incomplete delta must never execute'),
              event('response.function_call_arguments.done', response_id=response_id,
                    name=payload['name'], call_id=payload['call_id'], arguments=payload['arguments'])]
    if duplicate:
        events.append(event('response.output_item.done', response_id=response_id, item=payload))
    events.append(event('response.done', response={'id': response_id, 'status': status,
                                                  'output': [payload], 'usage': {'total_tokens': 10}}))
    return events


def reply_round(response_id='r1'):
    return [event('response.created', response={'id': response_id}),
            event('response.audio.delta', delta=base64.b64encode(REPLY).decode()),
            event('response.audio_transcript.done', transcript='现在看到一个杯子。'),
            event('response.done', response={'id': response_id, 'status': 'completed',
                                             'output': [], 'usage': {'total_tokens': 20}})]


def ask(ws, camera=None, **options):
    return omni.ask_omni(PCM, 'workspace-test', 'fixture-api-key', camera_tool=camera,
                         connector=lambda *a, **k: ws, **options)


def test_direct_answer_has_no_snapshot_and_no_image_or_extra_audio_upload():
    ws = FakeSocket(init_events()+reply_round())
    reply = ask(ws, camera=lambda: pytest.fail('model did not request a photo'))
    config = ws.sent[0]['session']
    assert config['tools'][0]['function']['name'] == 'take_photo'
    assert len(config['tools']) == 1 and config['turn_detection'] is None
    assert reply['tool_decision'] == 'direct_answer' and reply['tool_events'] == []
    assert reply['context']['external_tools'] == ['take_photo']
    assert not any(e['type'] == 'input_image_buffer.append' for e in ws.sent)
    assert b''.join(base64.b64decode(e['audio']) for e in ws.sent if 'audio' in e) == PCM
    assert reply['response_count'] == 1 and reply['usage'] == {'total_tokens': 20}


def test_real_function_call_waits_for_response_done_then_submits_photo_and_resumes_once():
    delivered = []

    class RecordingSocket(FakeSocket):
        def recv(self):
            raw = super().recv()
            if raw:
                delivered.append(json.loads(raw)['type'])
            return raw

    ws = RecordingSocket(init_events()+tool_round(duplicate=True)+[
        event('conversation.item.created'), event('input_audio_buffer.committed')]+reply_round('r2'))
    calls, observed = [], []

    def camera():
        assert delivered[-1] == 'response.done'
        assert not any(e['type'] == 'input_image_buffer.append' for e in ws.sent)
        calls.append(True)
        return PHOTO

    reply = ask(ws, camera=camera, on_tool_event=observed.append)
    assert calls == [True] and reply['tool_decision'] == 'take_photo'
    assert reply['pcm'] == REPLY and reply['response_count'] == 2
    assert reply['usage'] == {'total_tokens': 30}
    assert [e['status'] for e in observed] == ['requested', 'started', 'captured', 'submitted']
    assert observed[-1]['user_audio_resent'] is False
    assert observed[-1]['synthetic_carrier_audio_ms'] == 200
    sent = ws.sent
    outputs = [e for e in sent if e['type'] == 'conversation.item.create']
    assert len(outputs) == 1 and outputs[0]['item']['call_id'] == 'opaque ID 01'
    assert json.loads(outputs[0]['item']['output'])['image_sha256'] == omni.digest(PHOTO)
    images = [e for e in sent if e['type'] == 'input_image_buffer.append']
    assert len(images) == 1 and base64.b64decode(images[0]['image']) == PHOTO
    sent_pcm = [base64.b64decode(e['audio']) for e in sent if e['type'] == 'input_audio_buffer.append']
    assert b''.join(sent_pcm[:-1]) == PCM and sent_pcm[-1] == b'\0'*6400
    assert [e['type'] for e in sent].count('response.create') == 2


@pytest.mark.parametrize('payload,code', [
    (call(name='navigate_to'), 'tool_not_allowed'),
    (call(name='run_shell'), 'tool_not_allowed'),
    (call(arguments='[]'), 'camera_tool_arguments_invalid'),
    (call(arguments='{"path":"/etc/passwd"}'), 'camera_tool_arguments_invalid'),
    (call(arguments='{} trailing'), 'camera_tool_arguments_invalid'),
    (call(arguments='x'*4097), 'camera_tool_arguments_invalid'),
    (call(call_id=''), 'camera_tool_call_id_invalid'),
    (call(call_id='bad\nID'), 'camera_tool_call_id_invalid'),
    (call(call_id='fixture-api-key'), 'camera_tool_call_id_invalid'),
])
def test_unknown_tools_or_model_arguments_cannot_execute_any_local_action(payload, code):
    ws = FakeSocket(init_events()+tool_round(payload))
    with pytest.raises(omni.ProbeError, match='^'+code+'$') as exc:
        ask(ws, camera=lambda: pytest.fail('invalid tool executed'))
    assert 'fixture-api-key' not in str(exc.value) and ws.closed


@pytest.mark.parametrize('second_id', ['opaque ID 01', 'another ID'])
def test_repeated_tool_requests_cannot_take_a_second_photo(second_id):
    ws = FakeSocket(init_events()+tool_round()+[event('input_audio_buffer.committed')]+
                    tool_round(call(call_id=second_id), response_id='r2'))
    captures = []
    with pytest.raises(omni.ProbeError, match='camera_tool_budget_exhausted'):
        ask(ws, camera=lambda: captures.append(True) or PHOTO)
    assert captures == [True]


def test_two_calls_in_one_response_are_rejected_before_either_executes():
    events = tool_round()[:-1]+[
        event('response.function_call_arguments.done', response_id='r1',
              **{k: v for k, v in call(call_id='second').items() if k != 'type'})]
    ws = FakeSocket(init_events()+events)
    with pytest.raises(omni.ProbeError, match='camera_tool_budget_exhausted'):
        ask(ws, camera=lambda: pytest.fail('ambiguous multi-tool response executed'))


def test_failed_response_cannot_execute_a_completed_function_argument_event():
    ws = FakeSocket(init_events()+tool_round(status='failed'))
    with pytest.raises(omni.ProbeError, match='response_not_completed'):
        ask(ws, camera=lambda: pytest.fail('tool in failed response executed'))


def test_mismatched_response_id_cannot_execute_a_tool():
    events = tool_round()
    events[2]['response_id'] = 'stale-other-response'
    ws = FakeSocket(init_events()+events)
    with pytest.raises(omni.ProbeError, match='camera_tool_response_id_mismatch'):
        ask(ws, camera=lambda: pytest.fail('stale tool executed'))


def test_capture_failure_keeps_one_audio_request_and_never_claims_a_photo_was_submitted():
    ws = FakeSocket(init_events()+tool_round())
    observed = []

    def fail():
        raise RuntimeError('sensitive device failure detail')

    with pytest.raises(omni.ProbeError, match='^camera_tool_failed$'):
        ask(ws, camera=fail, on_tool_event=observed.append)
    assert [e['status'] for e in observed] == ['requested', 'started', 'failed']
    assert not any(e['type'] in {'input_image_buffer.append', 'conversation.item.create'} for e in ws.sent)
    assert sum(e['type'] == 'response.create' for e in ws.sent) == 1


def test_expiring_deadline_does_not_start_a_camera_capture():
    ws = FakeSocket(init_events()+tool_round())
    with pytest.raises(omni.ProbeError, match='insufficient_time_for_camera_tool'):
        ask(ws, camera=lambda: pytest.fail('deadline too short'), timeout_s=10)


@pytest.mark.parametrize('photo', [b'not jpeg', b'\xff\xd8'+b'x'*196608+b'\xff\xd9', None],
                         ids=['wrong-format', 'oversize', 'missing'])
def test_invalid_callback_image_cannot_be_uploaded(photo):
    ws = FakeSocket(init_events()+tool_round())
    with pytest.raises(omni.ProbeError, match='camera_tool_image_invalid'):
        ask(ws, camera=lambda: photo)
    assert not any(e['type'] == 'input_image_buffer.append' for e in ws.sent)


def test_cancel_during_tool_capture_closes_socket_and_does_not_continue_response():
    ws = FakeSocket(init_events()+tool_round())

    def cancel():
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        ask(ws, camera=cancel)
    assert ws.closed and sum(e['type'] == 'response.create' for e in ws.sent) == 1


def test_controller_does_not_precapture_and_audits_the_model_decision(tmp_path):
    bridge = VadFakeBridge([trigger(), None], [])

    def answer(pcm, camera_tool, on_tool_event):
        # Simulate a direct-answer model response. No local keyword routing.
        reply = result()
        reply.update(tool_decision='direct_answer', response_count=1, usage_by_response=[{}])
        return reply

    assert wake.run_sessions(bridge, answer, tmp_path, photo_policy='on_demand',
                             image_capture=lambda p: pytest.fail('eager photo'), say=lambda s: None) == 0
    audit = audits(tmp_path)[0]
    assert audit['tool_decision'] == 'direct_answer' and audit['tool_events'] == []
    assert 'input_image' not in audit and 'image_capture' not in audit['timings_ms']


def test_controller_captures_only_when_answer_engine_invokes_callback(tmp_path):
    bridge = VadFakeBridge([trigger(), None], [])
    captures = []

    def photo(directory):
        captures.append(directory)
        return PHOTO, {'image': {'sha256': omni.digest(PHOTO), 'path': str(directory/'input.jpg')}}

    def answer(pcm, camera_tool, on_tool_event):
        on_tool_event({'status': 'requested', 'name': 'take_photo', 'call_id': 'id'})
        assert camera_tool() == PHOTO
        reply = result()
        reply.update(tool_decision='take_photo', response_count=2, usage_by_response=[{}, {}])
        return reply

    assert wake.run_sessions(bridge, answer, tmp_path, photo_policy='on_demand',
                             image_capture=photo, say=lambda s: None) == 0
    audit = audits(tmp_path)[0]
    assert len(captures) == 1 and audit['tool_decision'] == 'take_photo'
    assert audit['input_image']['sha256'] == omni.digest(PHOTO)
    assert audit['timing_schema'] == 'monotonic_tool_dialogue_phases_v2'


def test_api_error_records_only_code_and_parameter_not_messages_or_credentials():
    ws = FakeSocket([event('error', error={'code': 'invalid_parameter', 'param': 'tools[0].function',
                                          'message': 'fixture-api-key and raw upstream details'})])
    with pytest.raises(omni.ProbeError) as caught:
        ask(ws, camera=lambda: PHOTO)
    assert caught.value.server_detail == {'code': 'invalid_parameter', 'param': 'tools[0].function'}
    assert 'fixture-api-key' not in str(caught.value.server_detail)


def test_ready_tone_failure_rearms_only_after_recording_is_safely_stopped(tmp_path):
    bridge = VadFakeBridge([trigger(), None], [])
    bridge.recording = False
    bridge.playback_diagnostics = {'failure': 'nonzero_exit', 'returncode': 1, 'audio_file': 'tone.wav'}

    def record(*args):
        raise wake.WakeError('alsa_playback_failed')

    def wait(seconds):
        assert seconds is None
        value = next(bridge.triggers)
        if value is None:
            raise KeyboardInterrupt
        return value

    bridge.record, bridge.wait_for_wake = record, wait
    with pytest.raises(KeyboardInterrupt):
        wake.run_sessions(bridge, lambda *a, **k: pytest.fail('failed tone uploaded'), tmp_path,
                          continuous=True, say=lambda s: None)
    audit = audits(tmp_path)[0]
    assert not audit['cloud_attempted'] and audit['recovery_action'] == 'await_new_wake'
    assert audit['playback_diagnostics']['returncode'] == 1


def test_ready_tone_failure_cannot_rearm_when_audio_stop_did_not_complete(tmp_path):
    bridge = VadFakeBridge([trigger(), trigger()], [])
    bridge.recording = True
    bridge.record = lambda *args: (_ for _ in ()).throw(wake.WakeError('alsa_playback_failed'))
    assert wake.run_sessions(bridge, lambda *a, **k: pytest.fail('cloud called'), tmp_path,
                             continuous=True, say=lambda s: None) == 2
    assert audits(tmp_path)[0]['recovery_action'] == 'exit'
