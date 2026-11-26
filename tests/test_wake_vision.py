"""Bind fresh photos to speech turns; camera failure/silence cannot call cloud."""

import json
import subprocess
from types import SimpleNamespace

import pytest

from scripts.audio_debug import vision_capture as vision
from scripts.audio_debug import wake_assistant as wake
from test_wake_assistant import VadFakeBridge, audits, result, trigger


def fixture_photo(directory, marker=b'one', **changes):
    directory.mkdir()
    path = directory/'input.jpg'
    data = b'\xff\xd8'+marker+b'\xff\xd9'
    path.write_bytes(data)
    meta = {'schema_version': 'live-rgb-snapshot-v1', 'source': 'live_ros_image',
            'requested_ros_ns': 6000, 'published_ros_ns': 6500, 'received_ros_ns': 7000,
            'image': {'path': str(path.resolve()), 'sha256': wake.omni.digest(data), 'bytes': len(data)}}
    meta.update(changes)
    (directory/'snapshot.json').write_text(json.dumps(meta), encoding='utf-8')
    return data, meta


def provider(tmp_path, monkeypatch, mutate=None, returncode=0):
    tool = tmp_path/'camera_snapshot.py'
    tool.write_text('# test tool')
    ticks = iter([5000, 8000])
    monkeypatch.setattr(vision.time, 'time_ns', lambda: next(ticks))
    monkeypatch.setenv('ROS_DOMAIN_ID', '77')
    monkeypatch.setenv('PYTHONPATH', '/isolated/audio/onnx')

    def run(args, **kwargs):
        assert kwargs['env']['ROS_DOMAIN_ID'] == '0'
        assert kwargs['env']['PYTHONPATH'] == '/system/ros'
        assert kwargs['timeout'] == 12
        from pathlib import Path
        folder = Path(args[args.index('--output-root')+1])
        data, meta = fixture_photo(folder/'fresh')
        if mutate:
            mutate(folder/'fresh', meta)
            (folder/'fresh/snapshot.json').write_text(json.dumps(meta), encoding='utf-8')
        return SimpleNamespace(returncode=returncode)

    return vision.LivePhotoCapture(tool, '/system/ros', runner=run)


def test_provider_uses_system_camera_environment_and_verifies_saved_bytes(tmp_path, monkeypatch):
    capture = provider(tmp_path, monkeypatch)
    turn = tmp_path/'turn'
    turn.mkdir()
    data, meta = capture(turn)
    assert data == b'\xff\xd8one\xff\xd9'
    assert meta['requested_after_speech'] is True
    assert meta['record_path'].endswith('snapshot.json')


@pytest.mark.parametrize('change,code', [
    (lambda folder, m: m.update(published_ros_ns=5000), 'camera_frame_not_fresh'),
    (lambda folder, m: m.update(requested_ros_ns=4000), 'camera_frame_not_fresh'),
    (lambda folder, m: m.update(received_ros_ns=3_000_000_000), 'camera_frame_not_fresh'),
    (lambda folder, m: m['image'].update(path=str(folder.parent.parent/'old.jpg')),
     'camera_image_outside_current_turn'),
    (lambda folder, m: (folder/'input.jpg').write_bytes(b'\xff\xd8changed\xff\xd9'),
     'camera_image_changed_before_upload'),
])
def test_old_mismatched_or_escaped_photo_is_rejected(tmp_path, monkeypatch, change, code):
    capture = provider(tmp_path, monkeypatch, mutate=change)
    turn = tmp_path/'turn'
    turn.mkdir()
    with pytest.raises(wake.WakeError, match=code):
        capture(turn)


def test_camera_process_failure_does_not_return_a_photo(tmp_path, monkeypatch):
    capture = provider(tmp_path, monkeypatch, returncode=2)
    turn = tmp_path/'turn'
    turn.mkdir()
    with pytest.raises(wake.WakeError, match='camera_capture_failed'):
        capture(turn)


def test_timeout_is_bounded_and_reported_without_subprocess_output(tmp_path):
    tool = tmp_path/'camera_snapshot.py'
    tool.write_text('# test tool')

    def run(args, **kwargs):
        raise subprocess.TimeoutExpired(args, 12, output='sensitive upstream output')

    with pytest.raises(wake.WakeError, match='^camera_capture_timeout$'):
        vision.LivePhotoCapture(tool, '', runner=run)(tmp_path)


def test_two_wakes_send_different_photos_with_their_own_recordings(tmp_path):
    events, uploads = [], []
    bridge = VadFakeBridge([trigger(), trigger(), None], events)
    number = [0]

    def photo(directory):
        events.append('photo')
        number[0] += 1
        return fixture_photo(directory/'vision', str(number[0]).encode())

    def answer(pcm, *, image):
        events.append('answer')
        uploads.append((pcm, image))
        return result()

    assert wake.run_sessions(bridge, answer, tmp_path, say=lambda t: None, image_capture=photo) == 0
    assert uploads[0][0] != uploads[1][0] and uploads[0][1] != uploads[1][1]
    assert events == ['wait', 'record', 'photo', 'answer', 'play']*2+['wait']
    for audit in audits(tmp_path):
        assert audit['cloud_completed'] and audit['input_image']['sha256']
        assert 'image_capture' in audit['timings_ms'] and not audit['inspection_evidence']


def test_no_wake_or_no_speech_never_captures_photo_or_calls_cloud(tmp_path):
    bridge = VadFakeBridge([trigger(), None], [], speech=False)
    assert wake.run_sessions(bridge, lambda *a, **k: pytest.fail('cloud called'), tmp_path,
                             image_capture=lambda p: pytest.fail('camera called'), say=lambda t: None) == 0
    assert not audits(tmp_path)[0]['cloud_attempted']


def test_missing_camera_stops_before_any_cloud_attempt(tmp_path):
    bridge = VadFakeBridge([trigger(), trigger()], [])

    def photo(directory):
        raise wake.WakeError('camera_capture_timeout')

    assert wake.run_sessions(bridge, lambda *a, **k: pytest.fail('cloud called'), tmp_path,
                             image_capture=photo, say=lambda t: None) == 2
    audit = audits(tmp_path)[0]
    assert audit['failed_phase'] == 'image_capture'
    assert not audit['cloud_attempted'] and bridge.records == 1
