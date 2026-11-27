"""Offline unit tests for VM RKNN INT8 export and ONNX vs RKNN parity scripts."""

import json
from pathlib import Path
import sys
from types import ModuleType

import numpy as np
from PIL import Image
import pytest

from scripts import compare_onnx_rknn, export_rknn_stage1


REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_sample_rgb(path: Path, width: int = 640, height: int = 480) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    gy, gx = np.indices((height, width))
    tex = (((gx // 8 + gy // 8) % 2) * 50 + 50).astype(np.uint8)
    arr = np.repeat(tex[:, :, None], 3, axis=2)
    arr[:, : width // 2, 0] = np.clip(arr[:, : width // 2, 0].astype(np.int32) + 120, 0, 255).astype(np.uint8)
    arr[: height // 2, :, 1] = np.clip(arr[: height // 2, :, 1].astype(np.int32) + 60, 0, 255).astype(np.uint8)
    Image.fromarray(arr, mode="RGB").save(path)
    return path


def test_resolve_calib_paths_handles_windows_paths_and_blocks_val_test_leaks(tmp_path):
    train_img = _make_sample_rgb(tmp_path / "results/yolo_dataset_stage1/images/train/g01_fallen_cup_0001_rgb.png")
    val_img = _make_sample_rgb(tmp_path / "results/yolo_dataset_stage1/images/val/g05_fallen_cup_0001_rgb.png")
    spoof_val = _make_sample_rgb(tmp_path / "copied/g09_person_lying_0001_rgb.png")

    split_manifest = tmp_path / "split_manifest.json"
    split_manifest.write_text(
        json.dumps({"splits": {"val": {"capture_ids": ["g09_person_lying_0001"]}, "test": {"capture_ids": []}}}),
        encoding="utf-8",
    )

    calib_ok = tmp_path / "calib_ok.txt"
    calib_ok.write_text(
        r"D:\FakeWinDrive\evibot\results\yolo_dataset_stage1\images\train\g01_fallen_cup_0001_rgb.png" + "\n",
        encoding="utf-8",
    )
    resolved = export_rknn_stage1.resolve_calib_paths(
        calib_ok, repo_root=tmp_path, split_manifest_path=split_manifest
    )
    assert resolved == [train_img.resolve()]

    calib_val_dir = tmp_path / "calib_val_dir.txt"
    calib_val_dir.write_text(str(val_img) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="val/test path"):
        export_rknn_stage1.resolve_calib_paths(
            calib_val_dir, repo_root=tmp_path, split_manifest_path=split_manifest
        )

    calib_cid_leak = tmp_path / "calib_cid.txt"
    calib_cid_leak.write_text(str(spoof_val) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="val/test capture_id"):
        export_rknn_stage1.resolve_calib_paths(
            calib_cid_leak, repo_root=tmp_path, split_manifest_path=split_manifest
        )


def test_prepare_letterbox_calib_and_mocked_rknn_export(tmp_path, monkeypatch):
    onnx_file = tmp_path / "dummy.onnx"
    onnx_file.write_bytes(b"dummy-onnx-content")
    img_path = _make_sample_rgb(tmp_path / "train/g02_cup_dry_0001_rgb.png", width=640, height=480)
    calib_txt = tmp_path / "calib.txt"
    calib_txt.write_text(str(img_path) + "\n", encoding="utf-8")
    out_rknn = tmp_path / "export/stage1.rknn"

    # First verify --prepare-only builds 640x640 RGB PNG with 114 letterbox border
    prep_manifest = export_rknn_stage1.export_onnx_to_rknn(
        onnx_path=onnx_file,
        output_rknn=out_rknn,
        calib_txt=calib_txt,
        classes_yaml=REPO_ROOT / "config/yolo_classes.yaml",
        stage="stage1",
        split_manifest_path=None,
        prepare_only=True,
    )
    assert prep_manifest["status"] == "prepared_only"
    assert prep_manifest["quantization"]["calib_image_count"] == 1
    assert prep_manifest["class_names"] == ["cup_dry", "fallen_cup", "water_spill", "floor_obstacle"]
    ds_lines = Path(prep_manifest["quantization"]["calib_dataset_txt"]).read_text(encoding="utf-8").splitlines()
    assert len(ds_lines) == 1
    lb_img = np.asarray(Image.open(ds_lines[0]))
    assert lb_img.shape == (640, 640, 3)
    assert tuple(int(v) for v in lb_img[0, 0]) == (114, 114, 114)

    # Next verify full RKNNToolkit2 call sequence via injected fake rknn.api.RKNN
    calls = []

    class FakeRKNN:
        def __init__(self, verbose=False):
            calls.append(("init", verbose))

        def config(self, **kwargs):
            calls.append(("config", kwargs))
            return 0

        def load_onnx(self, model):
            calls.append(("load_onnx", model))
            return 0

        def build(self, do_quantization=True, dataset=None):
            calls.append(("build", do_quantization, dataset))
            return 0

        def export_rknn(self, path):
            calls.append(("export_rknn", path))
            Path(path).write_bytes(b"fake-rknn-binary")
            return 0

        def release(self):
            calls.append(("release",))

    fake_rknn_pkg = ModuleType("rknn")
    fake_rknn_api = ModuleType("rknn.api")
    fake_rknn_api.RKNN = FakeRKNN
    fake_rknn_pkg.api = fake_rknn_api
    monkeypatch.setitem(sys.modules, "rknn", fake_rknn_pkg)
    monkeypatch.setitem(sys.modules, "rknn.api", fake_rknn_api)

    exp_manifest = export_rknn_stage1.export_onnx_to_rknn(
        onnx_path=onnx_file,
        output_rknn=out_rknn,
        calib_txt=calib_txt,
        classes_yaml=REPO_ROOT / "config/yolo_classes.yaml",
        stage="stage1",
        quant_mode="pure_int8",
        split_manifest_path=None,
        prepare_only=False,
        verbose=False,
    )
    assert exp_manifest["status"] == "exported"
    assert exp_manifest["rknn_sha256"] and out_rknn.is_file()
    cfg = next(item[1] for item in calls if item[0] == "config")
    assert cfg["mean_values"] == [[0, 0, 0]]
    assert cfg["std_values"] == [[255, 255, 255]]
    assert cfg["quant_img_RGB2BGR"] is False
    assert cfg["target_platform"] == "rk3588"
    assert calls[-1] == ("release",)


def test_evaluate_parity_exact_match_and_quantization_drift_detection(tmp_path):
    img_cup = _make_sample_rgb(tmp_path / "g01_fallen_cup_0001_rgb.png")
    img_clear = _make_sample_rgb(tmp_path / "g25_floor_obstacles_0001_rgb.png")
    # Ensure sharp gray checkerboard texture on clean corridor image so absence-is-clear verifies cleanly
    grid_y, grid_x = np.indices((480, 640))
    sharp = (((grid_x // 8 + grid_y // 8) % 2) * 120 + 40).astype(np.uint8)
    Image.fromarray(np.repeat(sharp[:, :, None], 3, axis=2), mode="RGB").save(img_clear)

    class_names = ["cup_dry", "fallen_cup", "water_spill", "floor_obstacle"]

    def fake_onnx(nchw: np.ndarray) -> np.ndarray:
        out = np.zeros((1, 8, 120), dtype=np.float32)
        # First sample has high red channel (200/255=0.784 > 0.70) while gray checkerboard <= 160/255=0.627
        if float(nchw[0, 0, 100, 10]) > 0.70:
            out[0, :4, 5] = [320.0, 320.0, 140.0, 140.0]
            out[0, 5, 5] = 0.91  # fallen_cup
        return out

    def fake_rknn_exact(nhwc: np.ndarray) -> np.ndarray:
        nchw = np.transpose(nhwc.astype(np.float32) / 255.0, (0, 3, 1, 2))
        return fake_onnx(nchw)

    parity_ok = compare_onnx_rknn.evaluate_parity(
        image_paths=[img_cup, img_clear],
        class_names=class_names,
        onnx_runner=fake_onnx,
        rknn_runner=fake_rknn_exact,
        rknn_kind="mock_exact",
        warmup=1,
    )
    assert parity_ok["parity_summary"]["top1_agreement_ratio"] == 1.0
    assert parity_ok["parity_summary"]["semantic_status_agreement_ratio"] == 1.0
    assert parity_ok["parity_summary"]["mean_matched_iou"] == pytest.approx(1.0)
    assert parity_ok["parity_summary"]["drift_image_count"] == 0

    def fake_rknn_drifted(nhwc: np.ndarray) -> np.ndarray:
        # Simulate INT8 score drop causing fallen_cup to miss below threshold on img_cup
        return np.zeros((1, 8, 120), dtype=np.float32)

    parity_drift = compare_onnx_rknn.evaluate_parity(
        image_paths=[img_cup, img_clear],
        class_names=class_names,
        onnx_runner=fake_onnx,
        rknn_runner=fake_rknn_drifted,
        rknn_kind="mock_drifted",
        warmup=1,
    )
    assert parity_drift["parity_summary"]["drift_image_count"] == 1
    assert parity_drift["drifts"][0]["image"] == "g01_fallen_cup_0001_rgb.png"
    assert parity_drift["drifts"][0]["onnx_status"] == "anomaly_detected"
    assert parity_drift["drifts"][0]["rknn_status"] == "not_detected"


def test_make_rknn_runner_simulator_builds_from_onnx_without_load_rknn(tmp_path, monkeypatch):
    onnx_file = tmp_path / "dummy.onnx"
    onnx_file.write_bytes(b"onnx")
    ds_file = tmp_path / "calib_letterbox_dataset.txt"
    ds_file.write_text("sample.png\n", encoding="utf-8")
    rknn_file = tmp_path / "dummy.rknn"
    calls = []

    class FakeSimRKNN:
        def __init__(self, verbose=False):
            calls.append(("init", verbose))

        def config(self, **kwargs):
            calls.append(("config", kwargs["quant_img_RGB2BGR"]))
            return 0

        def load_onnx(self, model):
            calls.append(("load_onnx", model))
            return 0

        def build(self, do_quantization=True, dataset=None):
            calls.append(("build", do_quantization, dataset))
            return 0

        def load_rknn(self, path):
            raise AssertionError("simulator must NOT call load_rknn")

        def init_runtime(self, target=None):
            calls.append(("init_runtime", target))
            return 0

        def inference(self, inputs, data_format=None):
            calls.append(("inference", inputs[0].shape, data_format))
            return [np.zeros((1, 8, 100), dtype=np.float32)]

        def release(self):
            calls.append(("release",))

    fake_rknn_pkg = ModuleType("rknn")
    fake_rknn_api = ModuleType("rknn.api")
    fake_rknn_api.RKNN = FakeSimRKNN
    fake_rknn_pkg.api = fake_rknn_api
    monkeypatch.setitem(sys.modules, "rknn", fake_rknn_pkg)
    monkeypatch.setitem(sys.modules, "rknn.api", fake_rknn_api)

    runner, release_fn, kind = compare_onnx_rknn.make_rknn_runner(
        rknn_file, runtime="sim", onnx_path=onnx_file, quant_mode="pure_int8"
    )
    assert kind == "rknn_toolkit2_simulator:pure_int8"
    out = runner(np.zeros((1, 640, 640, 3), dtype=np.uint8))
    assert out.shape == (1, 8, 100)
    release_fn()
    assert ("init_runtime", None) in calls
    assert calls[-1] == ("release",)


def test_select_yolov8_hybrid_tail_layers_and_hybrid_runner(tmp_path, monkeypatch):
    import yaml

    selected = export_rknn_stage1.select_yolov8_hybrid_tail_layers({
        "/model.0/conv/Conv_output_0": {},
        "/model.22/Concat_output_0": {},
        "/model.22/dfl/Softmax_output_0_sw_sw": {},
        "/model.22/Sigmoid_output_0_rs": {},
        "/model.22/Div_1_2mul_i1": {},
        "/model.22/Constant_12_output_0": {},
        "output0-rs": {},
        "output0": {},
        "output0_int8": {},
    })
    assert selected == {
        "/model.22/Concat_output_0": "float16",
        "/model.22/dfl/Softmax_output_0_sw_sw": "float16",
        "/model.22/Sigmoid_output_0_rs": "float16",
        "output0-rs": "float16",
        "output0": "float16",
    }

    onnx_file = tmp_path / "dummy.onnx"
    onnx_file.write_bytes(b"onnx")
    ds_file = tmp_path / "calib_letterbox_dataset.txt"
    ds_file.write_text("sample.png\n", encoding="utf-8")
    rknn_file = tmp_path / "dummy.rknn"
    calls = []

    class FakeHybridRKNN:
        def __init__(self, verbose=False):
            calls.append(("init", verbose))

        def config(self, **kwargs):
            return 0

        def load_onnx(self, model):
            return 0

        def hybrid_quantization_step1(self, dataset=None, proposal=False):
            Path("dummy.model").write_text("m", encoding="utf-8")
            Path("dummy.data").write_text("d", encoding="utf-8")
            Path("dummy.quantization.cfg").write_text(
                yaml.safe_dump({
                    "custom_quantize_layers": {},
                    "quantize_parameters": {
                        "/model.0/conv/Conv_output_0": {"dtype": "int8"},
                        "output0-rs": {"dtype": "int8"},
                        "output0": {"dtype": "int8"},
                        "output0_int8": {"dtype": "int8"},
                    },
                }, sort_keys=False),
                encoding="utf-8",
            )
            return 0

        def hybrid_quantization_step2(self, model_input, data_input, model_quantization_cfg):
            loaded = yaml.safe_load(Path(model_quantization_cfg).read_text(encoding="utf-8"))
            calls.append(("step2_custom", loaded["custom_quantize_layers"]))
            return 0

        def init_runtime(self, target=None):
            calls.append(("init_runtime", target))
            return 0

        def inference(self, inputs, data_format=None):
            return [np.zeros((1, 8, 100), dtype=np.float32)]

        def release(self):
            calls.append(("release",))

    fake_rknn_pkg = ModuleType("rknn")
    fake_rknn_api = ModuleType("rknn.api")
    fake_rknn_api.RKNN = FakeHybridRKNN
    fake_rknn_pkg.api = fake_rknn_api
    monkeypatch.setitem(sys.modules, "rknn", fake_rknn_pkg)
    monkeypatch.setitem(sys.modules, "rknn.api", fake_rknn_api)

    runner, release_fn, kind = compare_onnx_rknn.make_rknn_runner(
        rknn_file, runtime="sim", onnx_path=onnx_file, quant_mode="hybrid_head"
    )
    assert kind == "rknn_toolkit2_simulator:hybrid_head"
    out = runner(np.zeros((1, 640, 640, 3), dtype=np.uint8))
    assert out.shape == (1, 8, 100)
    release_fn()
    step2_custom = next(item[1] for item in calls if item[0] == "step2_custom")
    assert step2_custom == {"output0-rs": "float16", "output0": "float16"}


def test_frozen_onnx_reference_supports_board_parity_without_onnxruntime(tmp_path):
    img_cup = _make_sample_rgb(tmp_path / "g01_fallen_cup_0001_rgb.png")
    grid_y, grid_x = np.indices((480, 640))
    sharp = (((grid_x // 8 + grid_y // 8) % 2) * 120 + 40).astype(np.uint8)
    img_clear = tmp_path / "g25_floor_obstacles_0001_rgb.png"
    Image.fromarray(np.repeat(sharp[:, :, None], 3, axis=2), mode="RGB").save(img_clear)
    class_names = ["cup_dry", "fallen_cup", "water_spill", "floor_obstacle"]

    def fake_onnx(nchw: np.ndarray) -> np.ndarray:
        out = np.zeros((1, 8, 120), dtype=np.float32)
        if float(nchw[0, 0, 100, 10]) > 0.70:
            out[0, :4, 5] = [320.0, 320.0, 140.0, 140.0]
            out[0, 5, 5] = 0.91
        return out

    def fake_rknn(nhwc: np.ndarray) -> np.ndarray:
        nchw = np.transpose(nhwc.astype(np.float32) / 255.0, (0, 3, 1, 2))
        return fake_onnx(nchw)

    ref_data = compare_onnx_rknn.build_onnx_reference(
        image_paths=[img_cup, img_clear],
        class_names=class_names,
        onnx_runner=fake_onnx,
        warmup=1,
    )
    parity = compare_onnx_rknn.evaluate_parity(
        image_paths=[img_cup, img_clear],
        class_names=class_names,
        onnx_runner=None,
        rknn_runner=fake_rknn,
        rknn_kind="rknnlite_npu",
        warmup=1,
        onnx_ref_data=ref_data,
    )
    assert parity["onnx_reference_source"] == "frozen_json"
    assert parity["rknn_runtime_kind"] == "rknnlite_npu"
    assert parity["parity_summary"]["top1_agreement_ratio"] == 1.0
    assert parity["parity_summary"]["semantic_status_agreement_ratio"] == 1.0
    assert parity["parity_summary"]["mean_matched_iou"] == pytest.approx(1.0)
    assert parity["latency"]["onnx_model_infer"]["count"] == 2



