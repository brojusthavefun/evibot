"""Capture one new RGB image in the camera ROS domain before an Omni request."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time

if __package__:
    from . import omni_probe as omni
    from .camera_snapshot import frame_is_fresh
    from .mic_bridge import WakeError
else:
    import omni_probe as omni
    from camera_snapshot import frame_is_fresh
    from mic_bridge import WakeError


class LivePhotoCapture:
    def __init__(self, tool, ros_pythonpath, runner=None):
        self.tool = Path(tool).resolve()
        if not self.tool.is_file():
            raise WakeError("camera_snapshot_tool_missing")
        self.ros_pythonpath = ros_pythonpath
        self.runner = runner or subprocess.run

    def __call__(self, turn_dir):
        folder = Path(turn_dir) / "vision"
        folder.mkdir(exist_ok=False)
        env = os.environ.copy()
        # The camera uses the system ROS/cv2/NumPy environment, separate from
        # the audio process's isolated ONNX Runtime and NumPy dependencies.
        env.update(ROS_DOMAIN_ID="0", ROS_LOCALHOST_ONLY="1", PYTHONPATH=self.ros_pythonpath)
        started_ns = time.time_ns()
        try:
            proc = self.runner([sys.executable, str(self.tool), "--output-root", str(folder),
                                "--wait-seconds", "8"], env=env, capture_output=True,
                               text=True, timeout=12)
        except subprocess.TimeoutExpired:
            raise WakeError("camera_capture_timeout") from None
        except OSError:
            raise WakeError("camera_capture_unavailable") from None
        finished_ns = time.time_ns()
        if proc.returncode:
            raise WakeError("camera_capture_failed_check_camera_log")
        try:
            records = list(folder.glob("*/snapshot.json"))
            if len(records) != 1:
                raise WakeError("camera_snapshot_record_missing_or_ambiguous")
            meta = json.loads(records[0].read_text(encoding="utf-8"))
            requested, published, received = (meta[k] for k in (
                "requested_ros_ns", "published_ros_ns", "received_ros_ns"))
            if (meta.get("schema_version") != "live-rgb-snapshot-v1"
                    or meta.get("source") != "live_ros_image"
                    or any(type(v) is not int for v in (requested, published, received))
                    or requested < started_ns or received > finished_ns+100_000_000
                    or not frame_is_fresh(published, requested, received)):
                raise WakeError("camera_frame_not_fresh")
            path = Path(meta["image"]["path"]).resolve()
            if (path != records[0].parent.resolve()/"input.jpg"
                    or not path.is_relative_to(folder.resolve())):
                raise WakeError("camera_image_outside_current_turn")
            data = omni.load_image(path)
            if omni.digest(data) != meta["image"]["sha256"] or len(data) != meta["image"]["bytes"]:
                raise WakeError("camera_image_changed_before_upload")
            return data, {**meta, "record_path": str(records[0].resolve()),
                          "requested_after_speech": True}
        except (OSError, ValueError, KeyError, TypeError):
            raise WakeError("camera_snapshot_record_invalid") from None
