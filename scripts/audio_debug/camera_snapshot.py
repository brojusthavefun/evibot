#!/usr/bin/env python3
"""Save one newly published RGB image with provenance; no robot control/cloud."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
import uuid


def bgr_bytes(msg):
    """Respect sensor_msgs/Image row padding and explicit RGB/BGR encoding."""
    if msg.encoding not in {"rgb8", "bgr8"}:
        raise ValueError("camera_requires_rgb8_or_bgr8")
    width, height, step = int(msg.width), int(msg.height), int(msg.step)
    if not 1 <= width <= 1920 or not 1 <= height <= 1080 or not width*3 <= step <= 1920*3+4096:
        raise ValueError("camera_image_dimensions_invalid")
    data = bytes(msg.data)
    if len(data) != step*height:
        raise ValueError("camera_image_buffer_invalid")
    pixels = bytearray(b"".join(data[i*step:i*step+width*3] for i in range(height)))
    if msg.encoding == "rgb8":
        pixels[0::3], pixels[2::3] = pixels[2::3], pixels[0::3]
    return bytes(pixels)


def stamp_ns(msg):
    sec, nanosec = int(msg.header.stamp.sec), int(msg.header.stamp.nanosec)
    if sec < 0 or not 0 <= nanosec < 1_000_000_000:
        raise ValueError("camera_timestamp_invalid")
    return sec*1_000_000_000 + nanosec


def frame_is_fresh(published_ns, requested_ns, received_ns):
    # Require publication after this capture request, not an old cached frame.
    return (published_ns > requested_ns and
            -100_000_000 <= received_ns-published_ns <= 2_000_000_000)


def save_image(msg, directory, *, requested_ns, received_ns, topic):
    published_ns = stamp_ns(msg)
    if not frame_is_fresh(published_ns, requested_ns, received_ns):
        raise ValueError("camera_frame_not_fresh")
    pixels = bgr_bytes(msg)
    import cv2
    import numpy as np
    image = np.frombuffer(pixels, dtype=np.uint8).reshape(int(msg.height), int(msg.width), 3)
    jpeg = None
    for quality in (85, 70, 55, 40):
        ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if ok and len(encoded) <= 190_000:
            jpeg = encoded.tobytes()
            break
    if jpeg is None:
        raise ValueError("camera_jpeg_exceeds_upload_limit")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    path = directory / "input.jpg"
    with path.open("xb") as f:
        f.write(jpeg)
    meta = {
        "schema_version": "live-rgb-snapshot-v1", "capture_id": directory.name,
        "source": "live_ros_image", "topic": topic, "frame_id": msg.header.frame_id,
        "requested_ros_ns": requested_ns, "published_ros_ns": published_ns,
        "received_ros_ns": received_ns, "age_at_receive_ms": (received_ns-published_ns)/1e6,
        "width": int(msg.width), "height": int(msg.height), "source_encoding": msg.encoding,
        "source_step": int(msg.step), "jpeg_quality": quality,
        "image": {"path": str(path.resolve()), "bytes": len(jpeg),
                  "sha256": hashlib.sha256(jpeg).hexdigest()},
        "depth_recorded": False, "cloud_called": False, "inspection_evidence": False,
    }
    (directory / "snapshot.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def main(argv=None):
    parser = argparse.ArgumentParser(description="抓取请求后发布的单张 RGB 照片，不调用云端")
    parser.add_argument("--output-root", type=Path,
                        default=Path.home()/"evibot/results/audio-vision")
    parser.add_argument("--topic", default="/camera/color/image_raw")
    parser.add_argument("--wait-seconds", type=float, default=20)
    args = parser.parse_args(argv)
    if not 0 < args.wait_seconds <= 60:
        parser.error("等待时长须在 0–60 秒之间")
    node = None
    ros = None
    try:
        import rclpy as ros
        from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy
        from sensor_msgs.msg import Image
        ros.init()
        node = ros.create_node("evibot_rgb_snapshot_"+uuid.uuid4().hex[:8])
        requested_ns = node.get_clock().now().nanoseconds
        received = []

        def on_image(msg):
            now_ns = node.get_clock().now().nanoseconds
            if frame_is_fresh(stamp_ns(msg), requested_ns, now_ns) and not received:
                received.append((msg, now_ns))

        qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT,
                         durability=DurabilityPolicy.VOLATILE)
        sub = node.create_subscription(Image, args.topic, on_image, qos)
        deadline = time.monotonic() + args.wait_seconds
        while ros.ok() and not received and time.monotonic() < deadline:
            ros.spin_once(node, timeout_sec=0.1)
        if not received:
            raise ValueError("camera_no_fresh_rgb_frame")
        msg, received_ns = received[0]
        capture_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-"+uuid.uuid4().hex[:8]
        meta = save_image(msg, args.output_root/capture_id, requested_ns=requested_ns,
                          received_ns=received_ns, topic=args.topic)
        node.destroy_subscription(sub)
        print("新照片：", meta["image"]["path"])
        print("照片记录：", args.output_root/capture_id/"snapshot.json")
        print("仅保存本地 RGB；尚未调用大模型，未形成巡检结论。")
        return 0
    except KeyboardInterrupt:
        print("拍照已取消。")
        return 130
    except (OSError, ValueError, ImportError) as exc:
        print("拍照未完成：", str(exc))
        return 2
    finally:
        if node is not None:
            node.destroy_node()
        if ros is not None and ros.ok():
            ros.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
