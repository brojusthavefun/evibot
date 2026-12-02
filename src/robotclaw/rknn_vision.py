"""
RK3588 NPU (6 TOPS, RKNN-Toolkit2 INT8) 与 x86 虚拟机同源端侧视觉推理接口。

设计约束：
1. 延迟导入 `rknnlite.api.RKNNLite`、`onnxruntime`、`cv2` 与 `numpy`，
   保证宿主机无 NPU/ONNX/OpenCV 环境可正常导入与离线单测。
2. 板端 `.rknn` (RKNNLite) 与虚拟机 `.onnx` (ONNXRuntime) 共用同一套
   letterbox 前处理、YOLO NMS 后处理、深度 ROI 测距与 `rules.py` 契约映射。
3. 未安装对应运行时或尚未部署模型权重时，诚实返回 `is_ready() == False` 并由上层降级，
   绝不伪造正常检测结果。
"""

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

from .backends import RgbdFrame, VisionInferenceBackend, VisionOutput
from .interface import DetectionItem


# 与 src/agent/rules.py 对齐的标准巡检目标正常标签映射表
TARGET_NORMAL_LABELS: Dict[str, str] = {
    "front_door": "door_closed",
    "gas_stove": "knob_off",
    "corridor_passage": "corridor_passage_clear",
    "floor_obstacles": "floor_obstacles_clear",
    "fallen_cup": "cup_dry",
    "person_face": "person_face_clear",
    "person_bed": "person_bed_clear",
    "person_sofa": "person_sofa_clear",
    "bedroom_window": "bedroom_window_clear",
    "heater_appliance": "heater_appliance_clear",
    "kitchen_ceiling": "kitchen_ceiling_clear",
    "water_sink": "water_sink_clear",
    "bedroom_light_ac": "bedroom_light_ac_clear",
}

# 与 src/agent/rules.py::normal_label 保持一致的同义正常标签
TARGET_NORMAL_SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "fallen_cup": ("cup_dry", "cup_empty"),
    "heater_appliance": ("heater_appliance_clear", "power_off", "appliance_off"),
}

# 与 config/yolo_classes.yaml 对齐的靶标专属标签域（含正常与异常类），避免跨靶标背景误触发
TARGET_SPECIFIC_LABELS: Dict[str, Tuple[str, ...]] = {
    "front_door": ("door_closed", "door_open", "door_ajar", "door_unlocked"),
    "gas_stove": ("knob_off", "knob_on", "flame", "smoke"),
    "heater_appliance": ("heater_appliance_clear", "power_off", "appliance_off", "power_on"),
    "fallen_cup": ("cup_dry", "cup_empty", "fallen_cup", "water_spill", "spill"),
    "floor_obstacles": ("floor_obstacle", "floor_obstacles_clear", "passage_blocked"),
    "corridor_passage": ("corridor_passage_clear", "passage_blocked", "floor_obstacle"),
    "person_lying": ("person_lying", "fall_confirmed"),
}

KNOWN_TARGET_LABELS = frozenset(
    lbl for labels in TARGET_SPECIFIC_LABELS.values() for lbl in labels
)
GENERIC_HAZARD_LABELS = frozenset(
    {"abnormal", "hazard", "blocked", "smoke", "flame", "fall_confirmed"}
)
# 仅标注障碍物/阻断物的目标（如 T1 地面散落物、T5 通道净空）：
# 只有在视觉清晰且深度无近距遮挡时，“未检出异常框”才允许转换为 `<target>_clear`。
ABSENCE_IS_CLEAR_TARGETS = frozenset({"floor_obstacles", "corridor_passage"})


@dataclass(frozen=True)
class LetterboxInfo:
    """Letterbox 前处理几何映射参数，用于将检测框坐标准确反算回原图归一化坐标。"""

    scale: float
    pad_x: float
    pad_y: float
    orig_w: int
    orig_h: int
    input_w: int
    input_h: int


def is_rknn_runtime_available() -> bool:
    """检查当前环境是否可用 RKNNLite 运行时（不触发启动报错）。"""
    try:
        from rknnlite.api import RKNNLite  # noqa: F401
        return True
    except ImportError:
        return False


def is_onnx_runtime_available() -> bool:
    """检查当前环境是否可用 ONNXRuntime（用于 x86_64 虚拟机端侧同源推理联调）。"""
    try:
        import onnxruntime  # noqa: F401
        return True
    except ImportError:
        return False


def _to_2d_luma(rgb: Any) -> Optional[List[List[float]]]:
    """将任意列表/ndarray RGB 或灰度图转换为二维亮度矩阵用于纯 Python 清晰度兜底。"""
    if rgb is None:
        return None
    if hasattr(rgb, "tolist"):
        rgb = rgb.tolist()
    if not isinstance(rgb, (list, tuple)) or not rgb:
        return None
    if not isinstance(rgb[0], (list, tuple)) or not rgb[0]:
        return None

    matrix: List[List[float]] = []
    for row in rgb:
        luma_row: List[float] = []
        for pixel in row:
            if isinstance(pixel, (list, tuple)):
                vals = [float(c) for c in pixel[:3]]
                luma_row.append(sum(vals) / max(1, len(vals)))
            elif isinstance(pixel, (int, float)) and not isinstance(pixel, bool):
                luma_row.append(float(pixel))
            else:
                return None
        matrix.append(luma_row)
    return matrix


def compute_laplacian_sharpness(rgb: Any, norm_scale: float = 200.0) -> float:
    """
    计算图像局部清晰度评分，归一化至 (0.0, 1.0]。
    优先使用 NumPy 向量化计算，若宿主机未安装或输入为嵌套列表则平滑处理。
    """
    if rgb is None:
        return 0.0

    if hasattr(rgb, "ndim"):
        try:
            import numpy as np

            arr = np.asarray(rgb, dtype=np.float32)
            if arr.ndim == 3:
                luma = arr[:, :, :3].mean(axis=2)
            elif arr.ndim == 2:
                luma = arr
            else:
                return 0.0
            if luma.shape[0] < 3 or luma.shape[1] < 3:
                return 0.0
            lap = (
                luma[:-2, 1:-1]
                + luma[2:, 1:-1]
                + luma[1:-1, :-2]
                + luma[1:-1, 2:]
                - 4.0 * luma[1:-1, 1:-1]
            )
            variance = float(np.var(lap))
            if variance <= 1e-9:
                return 0.01
            score = 1.0 - math.exp(-variance / max(1.0, norm_scale))
            return max(0.01, min(1.0, score))
        except ImportError:
            pass

    matrix = _to_2d_luma(rgb)
    if matrix is None or len(matrix) < 3 or len(matrix[0]) < 3:
        return 0.0

    responses: List[float] = []
    rows, cols = len(matrix), len(matrix[0])
    for r in range(1, rows - 1):
        for c in range(1, cols - 1):
            lap = (
                matrix[r - 1][c]
                + matrix[r + 1][c]
                + matrix[r][c - 1]
                + matrix[r][c + 1]
                - 4.0 * matrix[r][c]
            )
            responses.append(lap)

    if not responses:
        return 0.0
    mean = sum(responses) / len(responses)
    variance = sum((v - mean) ** 2 for v in responses) / len(responses)
    if variance <= 1e-9:
        return 0.01
    score = 1.0 - math.exp(-variance / max(1.0, norm_scale))
    return max(0.01, min(1.0, score))


def crop_normalized_roi(rgb: Any, bbox: Sequence[float]) -> Any:
    """按归一化 [x_min, y_min, x_max, y_max] 裁剪图像 ROI。"""
    if rgb is None or len(bbox) != 4:
        return None
    x1, y1, x2, y2 = [float(v) for v in bbox]
    if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
        return None

    if hasattr(rgb, "shape") and len(rgb.shape) >= 2:
        h, w = int(rgb.shape[0]), int(rgb.shape[1])
        px1, px2 = max(0, int(x1 * w)), min(w, int(math.ceil(x2 * w)))
        py1, py2 = max(0, int(y1 * h)), min(h, int(math.ceil(y2 * h)))
        if px2 <= px1 or py2 <= py1:
            return None
        return rgb[py1:py2, px1:px2]

    if isinstance(rgb, (list, tuple)) and rgb and isinstance(rgb[0], (list, tuple)):
        h, w = len(rgb), len(rgb[0])
        px1, px2 = max(0, int(x1 * w)), min(w, int(math.ceil(x2 * w)))
        py1, py2 = max(0, int(y1 * h)), min(h, int(math.ceil(y2 * h)))
        if px2 <= px1 or py2 <= py1:
            return None
        return [row[px1:px2] for row in rgb[py1:py2]]

    return None


def _resize_rgb(arr: Any, new_w: int, new_h: int) -> Any:
    """优先使用 OpenCV 缩放图像，缺少 OpenCV 时使用纯 NumPy 最近邻重采样。"""
    try:
        import cv2

        return cv2.resize(arr, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    except ImportError:
        import numpy as np

        orig_h, orig_w = arr.shape[:2]
        y_idx = np.clip((np.arange(new_h) * orig_h) // max(1, new_h), 0, orig_h - 1)
        x_idx = np.clip((np.arange(new_w) * orig_w) // max(1, new_w), 0, orig_w - 1)
        return arr[np.ix_(y_idx, x_idx)]


def preprocess_letterbox(
    rgb: Any,
    input_size: Tuple[int, int] = (640, 640),
    normalize: bool = True,
    layout: str = "nchw",
) -> Tuple[Any, LetterboxInfo]:
    """
    将 RGB 图像等比缩放并填充至固定模型输入尺寸，供 RKNN 与 ONNX 共用。
    `input_size` 为 (input_h, input_w)；`layout` 支持 "nchw" 与 "nhwc"。
    """
    import numpy as np

    arr = np.asarray(rgb, dtype=np.uint8)
    if arr.ndim == 2:
        arr = np.repeat(arr[:, :, None], 3, axis=2)
    if arr.ndim != 3 or arr.shape[0] <= 0 or arr.shape[1] <= 0 or arr.shape[2] < 3:
        raise ValueError(f"Expected 2D/3D RGB image, got shape {arr.shape}")
    arr = arr[:, :, :3]

    orig_h, orig_w = int(arr.shape[0]), int(arr.shape[1])
    input_h, input_w = int(input_size[0]), int(input_size[1])
    scale = min(input_w / orig_w, input_h / orig_h)
    resized_w = max(1, int(round(orig_w * scale)))
    resized_h = max(1, int(round(orig_h * scale)))

    resized = _resize_rgb(arr, resized_w, resized_h)
    canvas = np.full((input_h, input_w, 3), 114, dtype=np.uint8)
    pad_x = (input_w - resized_w) // 2
    pad_y = (input_h - resized_h) // 2
    canvas[pad_y:pad_y + resized_h, pad_x:pad_x + resized_w] = resized

    tensor: Any = canvas
    if normalize:
        tensor = canvas.astype(np.float32) / 255.0
    if layout.lower() == "nchw":
        tensor = np.transpose(tensor, (2, 0, 1))[None, ...]
    elif layout.lower() == "nhwc":
        tensor = tensor[None, ...]
    else:
        raise ValueError(f"Unsupported tensor layout: {layout!r}")

    info = LetterboxInfo(
        scale=scale,
        pad_x=float(pad_x),
        pad_y=float(pad_y),
        orig_w=orig_w,
        orig_h=orig_h,
        input_w=input_w,
        input_h=input_h,
    )
    return np.ascontiguousarray(tensor), info


def _box_iou(box_a: Sequence[float], box_b: Sequence[float]) -> float:
    ix1 = max(box_a[0], box_b[0])
    iy1 = max(box_a[1], box_b[1])
    ix2 = min(box_a[2], box_b[2])
    iy2 = min(box_a[3], box_b[3])
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, box_a[2] - box_a[0]) * max(0.0, box_a[3] - box_a[1])
    area_b = max(0.0, box_b[2] - box_b[0]) * max(0.0, box_b[3] - box_b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0.0 else 0.0


def nms_boxes(
    boxes: Sequence[Sequence[float]],
    scores: Sequence[float],
    iou_threshold: float = 0.45,
    class_ids: Optional[Sequence[int]] = None,
) -> List[int]:
    """纯 Python/NumPy 贪心 NMS，支持按类别分组抑制，返回保留索引列表（按置信度降序）。"""
    if class_ids is not None and len(class_ids) != len(boxes):
        raise ValueError("class_ids length must match boxes length")
    order = sorted(range(len(scores)), key=lambda idx: scores[idx], reverse=True)
    kept: List[int] = []
    while order:
        best = order.pop(0)
        kept.append(best)
        best_cls = class_ids[best] if class_ids is not None else None
        order = [
            idx for idx in order
            if (class_ids is not None and class_ids[idx] != best_cls)
            or _box_iou(boxes[best], boxes[idx]) <= iou_threshold
        ]
    return kept


def estimate_box_depth(
    depth_map: Any,
    bbox: Sequence[float],
    max_valid_m: float = 8.0,
) -> Optional[float]:
    """从二维深度图 (m) 提取检测框中心 50% 区域的有效深度中位数。"""
    if depth_map is None or len(bbox) != 4:
        return None
    try:
        import numpy as np
    except ImportError:
        return None

    arr = np.asarray(depth_map, dtype=np.float32)
    if arr.ndim != 2 or arr.shape[0] <= 0 or arr.shape[1] <= 0:
        return None

    h, w = int(arr.shape[0]), int(arr.shape[1])
    x1, y1, x2, y2 = [float(v) for v in bbox]
    bw, bh = x2 - x1, y2 - y1
    cx1 = max(0, int((x1 + bw * 0.25) * w))
    cx2 = min(w, int(math.ceil((x2 - bw * 0.25) * w)))
    cy1 = max(0, int((y1 + bh * 0.25) * h))
    cy2 = min(h, int(math.ceil((y2 - bh * 0.25) * h)))
    if cx2 <= cx1 or cy2 <= cy1:
        return None

    patch = arr[cy1:cy2, cx1:cx2]
    valid = patch[np.isfinite(patch) & (patch > 0.05) & (patch <= max_valid_m)]
    if valid.size == 0:
        return None
    return float(np.median(valid))


def decode_yolo_detections(
    raw_output: Any,
    letterbox_info: LetterboxInfo,
    class_names: Optional[Sequence[str]] = None,
    conf_threshold: float = 0.50,
    iou_threshold: float = 0.45,
    yolo_format: str = "auto",
    depth_map: Any = None,
) -> List[DetectionItem]:
    """
    解码 YOLOv5 `(1, N, 5+C)` 或 YOLOv8/11 `(1, 4+C, N)` 输出张量为标准化 `DetectionItem`。
    支持自动反算 letterbox 偏移、类别 NMS 以及深度 ROI 中位数填充。
    """
    import numpy as np

    preds = np.asarray(raw_output, dtype=np.float32)
    if preds.ndim == 3 and preds.shape[0] == 1:
        preds = preds[0]
    if preds.ndim != 2 or preds.size == 0:
        return []

    fmt = yolo_format.lower()
    if fmt == "auto":
        # 标准 YOLOv8 输出为 (4+C, N)，通道维显著小于锚框数量 N (如 84 x 8400)
        if preds.shape[0] < preds.shape[1] and preds.shape[0] <= 128 and preds.shape[1] >= 100:
            fmt = "v8"
        else:
            fmt = "v5"

    if fmt == "v8":
        preds = preds.T
        if preds.shape[1] < 5:
            return []
        boxes_xywh = preds[:, :4]
        cls_scores = preds[:, 4:]
        best_cls = np.argmax(cls_scores, axis=1)
        best_conf = cls_scores[np.arange(preds.shape[0]), best_cls]
    elif fmt == "v5":
        if preds.shape[1] < 6:
            return []
        boxes_xywh = preds[:, :4]
        obj_conf = preds[:, 4]
        cls_scores = preds[:, 5:]
        best_cls = np.argmax(cls_scores, axis=1)
        best_conf = obj_conf * cls_scores[np.arange(preds.shape[0]), best_cls]
    else:
        raise ValueError(f"Unsupported yolo_format: {yolo_format!r}")

    keep_mask = best_conf >= float(conf_threshold)
    if not np.any(keep_mask):
        return []

    boxes_xywh = boxes_xywh[keep_mask]
    best_cls = best_cls[keep_mask]
    best_conf = best_conf[keep_mask]

    # 若模型直接输出 [0, 1] 归一化框坐标，则自动放大至模型输入像素坐标系再统一反算
    coord_scale_x = float(letterbox_info.input_w) if float(np.max(boxes_xywh)) <= 1.5 else 1.0
    coord_scale_y = float(letterbox_info.input_h) if float(np.max(boxes_xywh)) <= 1.5 else 1.0

    norm_boxes: List[List[float]] = []
    scores: List[float] = []
    class_ids: List[int] = []
    for row, cls_id, conf in zip(boxes_xywh, best_cls, best_conf):
        cx = float(row[0]) * coord_scale_x
        cy = float(row[1]) * coord_scale_y
        bw = float(row[2]) * coord_scale_x
        bh = float(row[3]) * coord_scale_y
        x1 = ((cx - bw * 0.5) - letterbox_info.pad_x) / letterbox_info.scale
        y1 = ((cy - bh * 0.5) - letterbox_info.pad_y) / letterbox_info.scale
        x2 = ((cx + bw * 0.5) - letterbox_info.pad_x) / letterbox_info.scale
        y2 = ((cy + bh * 0.5) - letterbox_info.pad_y) / letterbox_info.scale

        nx1 = max(0.0, min(1.0, x1 / letterbox_info.orig_w))
        ny1 = max(0.0, min(1.0, y1 / letterbox_info.orig_h))
        nx2 = max(0.0, min(1.0, x2 / letterbox_info.orig_w))
        ny2 = max(0.0, min(1.0, y2 / letterbox_info.orig_h))
        if nx2 <= nx1 or ny2 <= ny1:
            continue
        norm_boxes.append([nx1, ny1, nx2, ny2])
        scores.append(max(0.0, min(1.0, float(conf))))
        class_ids.append(int(cls_id))

    if not norm_boxes:
        return []

    kept_indices = nms_boxes(
        norm_boxes,
        scores,
        iou_threshold=iou_threshold,
        class_ids=class_ids,
    )
    detections: List[DetectionItem] = []
    for idx in kept_indices:
        cls_id = class_ids[idx]
        if class_names is not None and 0 <= cls_id < len(class_names):
            label = str(class_names[cls_id])
        else:
            label = f"class_{cls_id}"
        bbox = norm_boxes[idx]
        depth_val = estimate_box_depth(depth_map, bbox) if depth_map is not None else None
        detections.append(
            DetectionItem(
                label=label,
                confidence=scores[idx],
                bbox=bbox,
                depth=depth_val,
            )
        )
    return detections


def _allowed_normal_labels(target: str) -> set:
    expected = TARGET_NORMAL_LABELS.get(target, "")
    allowed = {
        "normal",
        "clear",
        f"{target.lower()}_normal",
        f"{target.lower()}_clear",
    }
    if expected:
        allowed.add(expected.lower())
    for syn in TARGET_NORMAL_SYNONYMS.get(target, ()):
        allowed.add(syn.lower())
    return allowed


def _partition_detections_for_target(
    target: str, detections: Sequence[DetectionItem]
) -> Tuple[List[DetectionItem], List[DetectionItem]]:
    """
    将检测框拆分为“与当前靶标语义相关”与“其他靶标的背景附带检出”。
    仅对已配置专属类别表的靶标屏蔽明确属于其他靶标的类别，保留通用异常或自定义标签。
    """
    if target not in TARGET_SPECIFIC_LABELS:
        return list(detections), []

    relevant_labels = set(_allowed_normal_labels(target))
    relevant_labels.update(lbl.lower() for lbl in TARGET_SPECIFIC_LABELS[target])
    relevant_labels.update(GENERIC_HAZARD_LABELS)

    relevant: List[DetectionItem] = []
    context: List[DetectionItem] = []
    for det in detections:
        lbl = det.label.lower()
        if lbl in KNOWN_TARGET_LABELS and lbl not in relevant_labels:
            context.append(det)
        else:
            relevant.append(det)
    return relevant, context


def _compute_luma_stats(rgb: Any) -> Tuple[float, float]:
    """计算图像亮度均值与标准差（0~255），优先 NumPy，缺省时回退纯 Python。"""
    if rgb is None:
        return 0.0, 0.0
    if hasattr(rgb, "ndim"):
        try:
            import numpy as np

            arr = np.asarray(rgb, dtype=np.float32)
            if arr.ndim == 3 and arr.shape[2] >= 3:
                luma = arr[:, :, :3].mean(axis=2)
            elif arr.ndim == 2:
                luma = arr
            else:
                return 0.0, 0.0
            if luma.size == 0:
                return 0.0, 0.0
            return float(np.mean(luma)), float(np.std(luma))
        except ImportError:
            pass

    matrix = _to_2d_luma(rgb)
    if not matrix:
        return 0.0, 0.0
    vals = [px for row in matrix for px in row]
    if not vals:
        return 0.0, 0.0
    mean = sum(vals) / len(vals)
    var = sum((v - mean) ** 2 for v in vals) / len(vals)
    return mean, math.sqrt(var)


def assess_visual_frame_quality(
    rgb: Any,
    depth: Any = None,
    subthreshold_hazard_max: float = 0.0,
) -> Dict[str, Any]:
    """
    基于图像清晰度、亮度对比度与 Astra 深度图共同估计真实遮挡度与可视清晰性，
    禁止由正常/异常标签硬编码决定遮挡率或盲目把黑屏/模糊帧当安全。
    """
    from .backends import DepthSafetyEstimator

    sharpness = compute_laplacian_sharpness(rgb)
    luma_mean, luma_std = _compute_luma_stats(rgb)

    if luma_mean < 15.0 or luma_std < 8.0:
        rgb_occlusion = 0.85
        obscure_reason: Optional[str] = "dark_or_uniform_frame"
    elif sharpness < 0.05:
        rgb_occlusion = 0.85
        obscure_reason = "frame_extremely_blurry"
    elif sharpness < 0.24:
        rgb_occlusion = min(0.90, round(0.04 + (0.24 - sharpness) / 0.19 * 0.28, 4))
        obscure_reason = "frame_blurry" if rgb_occlusion >= 0.20 else None
    else:
        rgb_occlusion = max(0.01, round(0.04 * (1.0 - min(1.0, sharpness)) / 0.76, 4))
        obscure_reason = None

    depth_assessment = DepthSafetyEstimator().assess(depth) if depth is not None else None
    if depth_assessment is not None:
        combined_occlusion = max(rgb_occlusion, float(depth_assessment.estimated_occlusion))
    else:
        combined_occlusion = rgb_occlusion
    combined_occlusion = max(0.0, min(1.0, round(combined_occlusion, 4)))

    rgb_clear = (luma_mean >= 15.0) and (luma_std >= 8.0) and (sharpness >= 0.20)
    depth_clear = (
        depth_assessment is None
        or (
            depth_assessment.estimated_occlusion < 0.20
            and depth_assessment.valid_ratio >= 0.15
            and depth_assessment.safe_for_approach
        )
    )
    frame_clear = rgb_clear and depth_clear and (combined_occlusion < 0.20)

    if not frame_clear:
        clear_confidence = 0.0
    elif depth_assessment is not None:
        clear_confidence = min(0.95, 0.895 + 0.055 * min(1.0, sharpness) * (1.0 - combined_occlusion))
    else:
        # 无深度图时降低无框通道净空的上限置信度（可满足视觉清晰 L0，但不越过 L1 0.90 门槛）
        clear_confidence = min(0.87, 0.845 + 0.025 * min(1.0, sharpness))

    sub_score = max(0.0, min(1.0, float(subthreshold_hazard_max)))
    if sub_score >= 0.25:
        clear_confidence = min(clear_confidence, max(0.30, 1.0 - sub_score))

    clear_depth_m = None
    if depth_assessment is not None and depth_assessment.min_distance_m is not None:
        clear_depth_m = round(float(depth_assessment.min_distance_m), 4)

    return {
        "sharpness": round(float(sharpness), 4),
        "luma_mean": round(float(luma_mean), 2),
        "luma_std": round(float(luma_std), 2),
        "rgb_occlusion": round(float(rgb_occlusion), 4),
        "depth_occlusion": (
            round(float(depth_assessment.estimated_occlusion), 4)
            if depth_assessment is not None
            else None
        ),
        "occlusion": combined_occlusion,
        "frame_clear": frame_clear,
        "clear_confidence": round(float(clear_confidence), 4),
        "clear_depth_m": clear_depth_m,
        "obscure_reason": obscure_reason or (depth_assessment.reason if depth_assessment else None),
        "subthreshold_hazard_max": round(sub_score, 4),
    }


def _max_subthreshold_hazard_score(
    raw_output: Any,
    target_name: Optional[str],
    class_names: Optional[Sequence[str]],
    conf_threshold: float,
    yolo_format: str = "auto",
) -> float:
    """检查低于 conf_threshold 的弱障碍/异常候选分数，防止阈值边界漏检被直接放行。"""
    if not target_name or not class_names:
        return 0.0
    target = str(target_name)
    allowed_normal = _allowed_normal_labels(target)
    relevant_hazards = {
        lbl.lower()
        for lbl in TARGET_SPECIFIC_LABELS.get(target, ())
        if lbl.lower() not in allowed_normal
    }
    if not relevant_hazards:
        return 0.0

    import numpy as np

    preds = np.asarray(raw_output, dtype=np.float32)
    if preds.ndim == 3 and preds.shape[0] == 1:
        preds = preds[0]
    if preds.ndim != 2 or preds.size == 0:
        return 0.0

    fmt = yolo_format.lower()
    if fmt == "auto":
        fmt = "v8" if (preds.shape[0] < preds.shape[1] and preds.shape[0] <= 128 and preds.shape[1] >= 100) else "v5"
    if fmt == "v8":
        preds = preds.T
        if preds.shape[1] < 5:
            return 0.0
        cls_scores = preds[:, 4:]
    elif fmt == "v5":
        if preds.shape[1] < 6:
            return 0.0
        cls_scores = preds[:, 5:] * preds[:, 4:5]
    else:
        return 0.0

    max_score = 0.0
    for idx, cname in enumerate(class_names):
        if idx < cls_scores.shape[1] and str(cname).lower() in relevant_hazards:
            score = float(np.max(cls_scores[:, idx]))
            if score < float(conf_threshold):
                max_score = max(max_score, score)
    return max_score


def build_vision_output(
    target_name: Optional[str],
    detections: List[DetectionItem],
    occlusion: Optional[float] = None,
    frame_clear: Optional[bool] = None,
    clear_confidence: Optional[float] = None,
    clear_depth_m: Optional[float] = None,
    frame_quality: Optional[Dict[str, Any]] = None,
) -> VisionOutput:
    """
    根据检测结果与 `src/agent/rules.py` 契约构建标准化 `VisionOutput`。
    - 按靶标过滤其他目标的背景类别，避免跨靶标互相污染。
    - `floor_obstacles` / `corridor_passage` 仅在明确验证画面清晰且未遮挡时允许无框转 `clear`。
    - 遮挡度优先采用实际深度/视觉质量估计，无图像上下文时按检测置信度对称推算而非硬编码正常/异常常数。
    """
    target = target_name or ""
    target_detections, context_detections = _partition_detections_for_target(target, detections)
    allowed_normal = _allowed_normal_labels(target)

    if occlusion is not None:
        resolved_occlusion = max(0.0, min(1.0, float(occlusion)))
    elif target_detections:
        strongest_conf = max(0.0, min(1.0, max(float(d.confidence) for d in target_detections)))
        resolved_occlusion = max(0.02, min(0.25, round(0.25 * (1.0 - strongest_conf), 4)))
    else:
        resolved_occlusion = 0.50

    context_meta = [
        {"label": d.label, "confidence": round(float(d.confidence), 4)}
        for d in context_detections
    ]

    if not target_detections:
        if (
            target in ABSENCE_IS_CLEAR_TARGETS
            and frame_clear is True
            and resolved_occlusion < 0.20
        ):
            clear_label = TARGET_NORMAL_LABELS.get(target, f"{target}_clear")
            conf = 0.88 if clear_confidence is None else max(0.0, min(1.0, float(clear_confidence)))
            status = "clear" if conf >= 0.70 else "uncertain_subthreshold"
            clear_det = DetectionItem(
                label=clear_label,
                confidence=round(conf, 4),
                bbox=[0.0, 0.0, 1.0, 1.0],
                depth=clear_depth_m,
            )
            scene_graph: Dict[str, Any] = {
                "target": target,
                "status": status,
                "absence_verified": True,
            }
            if context_meta:
                scene_graph["context_detections"] = context_meta
            if frame_quality is not None:
                scene_graph["frame_quality"] = dict(frame_quality)
            return VisionOutput(
                detections=[clear_det],
                scene_graph=scene_graph,
                occlusion=resolved_occlusion,
                is_valid=True,
                error_message=None,
            )

        is_occluded = (frame_clear is False) or (occlusion is not None and resolved_occlusion >= 0.20)
        status = "occluded" if is_occluded else "not_detected"
        # 对于“须看见实体才确认”的靶标或画面已被遮挡/不清晰的情况，维持 >= 0.50 未确认遮挡度
        out_occlusion = max(resolved_occlusion, 0.50)
        scene_graph = {"target": target, "status": status}
        if context_meta:
            scene_graph["context_detections"] = context_meta
        if frame_quality is not None:
            scene_graph["frame_quality"] = dict(frame_quality)
        return VisionOutput(
            detections=[],
            scene_graph=scene_graph,
            occlusion=out_occlusion,
            is_valid=True,
            error_message=None,
        )

    labels_lower = [d.label.lower() for d in target_detections]
    all_normal = all(lbl in allowed_normal for lbl in labels_lower)
    scene_graph = {
        "target": target,
        "status": "clear" if all_normal else "anomaly_detected",
    }
    # 对齐 src/agent/rules.py::normal_label 与 Golden Case 1 契约：
    # 仅当目标为 front_door 且全部检测框均为 door_closed 时设置 door_state="closed_and_locked"
    if target == "front_door" and all(lbl == "door_closed" for lbl in labels_lower):
        scene_graph["door_state"] = "closed_and_locked"
    if context_meta:
        scene_graph["context_detections"] = context_meta
    if frame_quality is not None:
        scene_graph["frame_quality"] = dict(frame_quality)

    return VisionOutput(
        detections=target_detections,
        scene_graph=scene_graph,
        occlusion=resolved_occlusion,
        is_valid=True,
        error_message=None,
    )


class RknnVisionBackend(VisionInferenceBackend):
    """
    RK3588 NPU 与 x86 虚拟机同源端侧视觉推理后端。

    - model_path: `.rknn`（RK3588 RKNNLite）或 `.onnx`（x86_64 虚拟机 ONNXRuntime）。
    - inference_fn: 可选自定义回调 `fn(rgb, depth, target_name) -> VisionOutput`，
      便于在仿真/单测时注入替代推理器而无需模型权重。
    """

    def __init__(
        self,
        model_path: Optional[Union[str, Path]] = None,
        conf_threshold: float = 0.50,
        npu_core_mask: int = 0,
        inference_fn: Optional[Callable[[Any, Any, Optional[str]], VisionOutput]] = None,
        class_names: Optional[Sequence[str]] = None,
        input_size: Tuple[int, int] = (640, 640),
        iou_threshold: float = 0.45,
        yolo_format: str = "auto",
    ):
        self.model_path = Path(model_path) if model_path is not None else None
        self.conf_threshold = conf_threshold
        self.npu_core_mask = npu_core_mask
        self._inference_fn = inference_fn
        self.class_names = list(class_names) if class_names is not None else None
        self.input_size = (int(input_size[0]), int(input_size[1]))
        self.iou_threshold = float(iou_threshold)
        self.yolo_format = yolo_format

        self._rknn = None
        self._ort_session = None
        self._ort_input_name: Optional[str] = None
        self._backend_kind: Optional[str] = None
        self._initialized = False
        self.last_error: Optional[str] = None

    def initialize(self) -> bool:
        """延迟加载 RKNNLite 或 ONNXRuntime 与模型；宿主机无运行时会安全返回 False。"""
        if self._inference_fn is not None:
            self._backend_kind = "callback"
            self._initialized = True
            self.last_error = None
            return True

        if self.model_path is None or not self.model_path.is_file():
            self.last_error = "rknn_model_missing"
            self._initialized = False
            return False

        suffix = self.model_path.suffix.lower()
        if suffix == ".onnx":
            return self._initialize_onnx()
        return self._initialize_rknn()

    def _initialize_rknn(self) -> bool:
        try:
            from rknnlite.api import RKNNLite
        except ImportError:
            self.last_error = "rknnlite_runtime_unavailable"
            self._initialized = False
            return False

        rknn = RKNNLite()
        ret = rknn.load_rknn(str(self.model_path))
        if ret != 0:
            self.last_error = f"rknn_load_failed:{ret}"
            return False
        ret = rknn.init_runtime(core_mask=self.npu_core_mask)
        if ret != 0:
            self.last_error = f"rknn_init_runtime_failed:{ret}"
            return False

        self._rknn = rknn
        self._backend_kind = "rknn"
        self._initialized = True
        self.last_error = None
        return True

    def _initialize_onnx(self) -> bool:
        try:
            import onnxruntime as ort
        except ImportError:
            self.last_error = "onnxruntime_unavailable"
            self._initialized = False
            return False

        try:
            session = ort.InferenceSession(
                str(self.model_path), providers=["CPUExecutionProvider"]
            )
            inputs = session.get_inputs()
            if not inputs:
                self.last_error = "onnx_model_no_inputs"
                return False
            self._ort_session = session
            self._ort_input_name = inputs[0].name
            self._backend_kind = "onnx"
            self._initialized = True
            self.last_error = None
            return True
        except Exception as exc:
            self.last_error = f"onnx_load_failed:{exc}"
            self._initialized = False
            return False

    def is_ready(self) -> bool:
        if self._inference_fn is not None:
            return True
        if self._initialized and (self._rknn is not None or self._ort_session is not None):
            return True
        return False

    def _run_model(self, rgb: Any, depth: Any, target_name: Optional[str]) -> VisionOutput:
        if self._backend_kind == "onnx" and self._ort_session is not None:
            tensor, lb_info = preprocess_letterbox(
                rgb, input_size=self.input_size, normalize=True, layout="nchw"
            )
            outputs = self._ort_session.run(None, {self._ort_input_name: tensor})
        elif self._backend_kind == "rknn" and self._rknn is not None:
            tensor, lb_info = preprocess_letterbox(
                rgb, input_size=self.input_size, normalize=False, layout="nhwc"
            )
            outputs = self._rknn.inference(inputs=[tensor])
        else:
            return VisionOutput(
                detections=[],
                scene_graph={"target": target_name or "", "status": "detector_unavailable"},
                occlusion=1.0,
                is_valid=False,
                error_message=self.last_error or "vision_backend_unavailable",
            )

        if not outputs:
            return VisionOutput(
                detections=[],
                scene_graph={"target": target_name or "", "status": "empty_model_output"},
                occlusion=1.0,
                is_valid=False,
                error_message="vision_model_empty_output",
            )

        detections = decode_yolo_detections(
            outputs[0],
            lb_info,
            class_names=self.class_names,
            conf_threshold=self.conf_threshold,
            iou_threshold=self.iou_threshold,
            yolo_format=self.yolo_format,
            depth_map=depth,
        )
        sub_max = _max_subthreshold_hazard_score(
            outputs[0],
            target_name=target_name,
            class_names=self.class_names,
            conf_threshold=self.conf_threshold,
            yolo_format=self.yolo_format,
        )
        quality = assess_visual_frame_quality(rgb, depth=depth, subthreshold_hazard_max=sub_max)
        return build_vision_output(
            target_name,
            detections,
            occlusion=quality["occlusion"],
            frame_clear=quality["frame_clear"],
            clear_confidence=quality["clear_confidence"],
            clear_depth_m=quality["clear_depth_m"],
            frame_quality=quality,
        )

    def detect(self, frame: RgbdFrame, target_name: str) -> VisionOutput:
        if frame is None or frame.rgb is None:
            return VisionOutput(
                detections=[],
                scene_graph={"target": target_name, "status": "frame_missing"},
                occlusion=1.0,
                is_valid=False,
                error_message="camera_frame_missing",
            )

        if self._inference_fn is not None:
            return self._inference_fn(frame.rgb, frame.depth, target_name)

        if not self.is_ready() and not self.initialize():
            return VisionOutput(
                detections=[],
                scene_graph={"target": target_name, "status": "detector_unavailable"},
                occlusion=1.0,
                is_valid=False,
                error_message=self.last_error or "rknn_backend_unavailable",
            )

        return self._run_model(frame.rgb, frame.depth, target_name)

    def detect_roi(
        self,
        frame: RgbdFrame,
        bbox: Sequence[float],
        target_name: Optional[str] = None,
        zoom_level: float = 2.0,
    ) -> Tuple[float, List[DetectionItem], Optional[str]]:
        if frame is None or frame.rgb is None:
            return 0.0, [], "camera_frame_missing"

        roi = crop_normalized_roi(frame.rgb, bbox)
        if roi is None:
            return 0.0, [], "invalid_zoom_bbox"

        sharpness = compute_laplacian_sharpness(roi)
        if self._inference_fn is not None:
            output = self._inference_fn(roi, None, target_name)
            if not output.is_valid:
                return 0.0, [], output.error_message or "zoom_inference_invalid"
            return sharpness, output.detections, output.error_message

        if not self.is_ready() and not self.initialize():
            return 0.0, [], self.last_error or "zoom_backend_unavailable"

        output = self._run_model(roi, None, target_name)
        if not output.is_valid:
            return 0.0, [], output.error_message or "zoom_inference_invalid"
        return sharpness, output.detections, output.error_message

    def close(self) -> None:
        if self._rknn is not None and hasattr(self._rknn, "release"):
            self._rknn.release()
        self._rknn = None
        self._ort_session = None
        self._ort_input_name = None
        self._backend_kind = None
        self._initialized = False
