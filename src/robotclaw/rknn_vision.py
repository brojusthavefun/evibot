"""
RK3588 NPU (6 TOPS, RKNN-Toolkit2 INT8) 端侧视觉推理接口骨架。

设计约束：
1. 延迟导入 `rknnlite.api.RKNNLite` 与 `cv2`/`numpy`，保证宿主机无 NPU/OpenCV 环境可正常导入与单测。
2. 未安装 `rknnlite` 或尚未部署实测 `.rknn` 模型时，诚实返回 `is_ready() == False` 并由上层降级，
   绝不伪造正常检测结果。
"""

import math
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

from .backends import RgbdFrame, VisionInferenceBackend, VisionOutput
from .interface import DetectionItem


# 与 src/agent/rules.py 对齐的标准巡检目标正常标签映射表（待真实模型类别导出后复核）
TARGET_NORMAL_LABELS: Dict[str, str] = {
    "front_door": "door_closed",
    "gas_stove": "knob_off",
    "corridor_passage": "corridor_passage_clear",
    "floor_obstacles": "floor_obstacles_clear",
    "person_face": "person_face_clear",
    "person_bed": "person_bed_clear",
    "person_sofa": "person_sofa_clear",
    "bedroom_window": "bedroom_window_clear",
    "heater_appliance": "heater_appliance_clear",
    "kitchen_ceiling": "kitchen_ceiling_clear",
    "water_sink": "water_sink_clear",
    "bedroom_light_ac": "bedroom_light_ac_clear",
}


def is_rknn_runtime_available() -> bool:
    """检查当前环境是否可用 RKNNLite 运行时（不触发启动报错）。"""
    try:
        from rknnlite.api import RKNNLite  # noqa: F401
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
    优先使用 OpenCV/NumPy，若宿主机未安装则回退至纯 Python 离散拉普拉斯方差。
    """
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
    # 平滑映射至 (0, 1]，确保高质量非零图像满足 rules.zoom_normal 的 (0, 1] 契约
    score = 1.0 - math.exp(-variance / max(1.0, norm_scale))
    return max(0.01, min(1.0, score))


def crop_normalized_roi(rgb: Any, bbox: Sequence[float]) -> Any:
    """按归一化 [x_min, y_min, x_max, y_max] 裁剪图像 ROI。"""
    if rgb is None or len(bbox) != 4:
        return None
    x1, y1, x2, y2 = [float(v) for v in bbox]
    if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
        return None

    if hasattr(rgb, "shape"):
        h, w = rgb.shape[:2]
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


class RknnVisionBackend(VisionInferenceBackend):
    """
    RK3588 NPU 推理骨架。

    - model_path: 待部署的 INT8 `.rknn` 模型路径（实物/模型导出后填写）。
    - inference_fn: 可选自定义回调 `fn(rgb, depth, target_name) -> VisionOutput`，
      便于在虚拟机/宿主机联调测试时注入轻量替代推理器而无需真实 NPU。
    """

    def __init__(
        self,
        model_path: Optional[Union[str, Path]] = None,
        conf_threshold: float = 0.50,
        npu_core_mask: int = 0,
        inference_fn: Optional[Callable[[Any, Any, Optional[str]], VisionOutput]] = None,
    ):
        self.model_path = Path(model_path) if model_path is not None else None
        self.conf_threshold = conf_threshold
        self.npu_core_mask = npu_core_mask
        self._inference_fn = inference_fn
        self._rknn = None
        self._initialized = False
        self.last_error: Optional[str] = None

    def initialize(self) -> bool:
        """延迟加载 RKNNLite 运行时与模型；宿主机无运行时会安全返回 False。"""
        if self._inference_fn is not None:
            self._initialized = True
            self.last_error = None
            return True

        if self.model_path is None or not self.model_path.is_file():
            self.last_error = "rknn_model_missing"
            self._initialized = False
            return False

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
        self._initialized = True
        self.last_error = None
        return True

    def is_ready(self) -> bool:
        if self._inference_fn is not None:
            return True
        if self._initialized and self._rknn is not None:
            return True
        return False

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

        # TODO(S100Plus实物/模型导出后补齐): 按实际 .rknn 模型前处理(letterbox/BGR->RGB)与后处理(NMS/类别解码)
        return VisionOutput(
            detections=[],
            scene_graph={"target": target_name, "status": "postprocess_not_implemented"},
            occlusion=1.0,
            is_valid=False,
            error_message="rknn_postprocess_pending_model_export",
        )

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

        return 0.0, [], "rknn_postprocess_pending_model_export"

    def close(self) -> None:
        if self._rknn is not None and hasattr(self._rknn, "release"):
            self._rknn.release()
        self._rknn = None
        self._initialized = False
