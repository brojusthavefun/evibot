"""Camera byte layout and freshness checks; no ROS, camera or cloud required."""

from types import SimpleNamespace

import pytest

from scripts.audio_debug.camera_snapshot import bgr_bytes, frame_is_fresh, stamp_ns


def image(**changes):
    values = dict(width=2, height=2, step=8, encoding='rgb8',
                  data=bytes([255, 0, 0, 0, 255, 0, 99, 99, 0, 0, 255, 0, 0, 0, 88, 88]))
    values.update(changes)
    return SimpleNamespace(**values)


def test_rgb_padding_is_removed_and_channels_reordered_without_touching_rows():
    assert bgr_bytes(image()) == bytes([0, 0, 255, 0, 255, 0, 255, 0, 0, 0, 0, 0])


def test_bgr_padding_is_removed_without_channel_swap():
    assert bgr_bytes(image(encoding='bgr8')) == bytes([255, 0, 0, 0, 255, 0, 0, 0, 255, 0, 0, 0])


@pytest.mark.parametrize('changes', [dict(encoding='16UC1'), dict(step=5), dict(width=0),
                                    dict(height=1081), dict(data=b'\0'*15)])
def test_invalid_layout_is_rejected(changes):
    with pytest.raises(ValueError):
        bgr_bytes(image(**changes))


def test_frames_must_be_new_after_this_request_and_not_stale_or_far_in_future():
    request = 10_000_000_000
    assert frame_is_fresh(request+1, request, request+50_000_000)
    assert not frame_is_fresh(request, request, request+50_000_000)
    assert not frame_is_fresh(request+1, request, request+3_000_000_000)
    assert not frame_is_fresh(request+500_000_000, request, request+100_000_000)


def test_ros_stamp_validation_and_exact_nanoseconds():
    msg = SimpleNamespace(header=SimpleNamespace(stamp=SimpleNamespace(sec=10, nanosec=123)))
    assert stamp_ns(msg) == 10_000_000_123
    msg.header.stamp.nanosec = 1_000_000_000
    with pytest.raises(ValueError):
        stamp_ns(msg)
