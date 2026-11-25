"""Source isolation and failure-before-write for the vendor overlay builder."""

import hashlib
import json

import pytest

from scripts.audio_debug import prepare_mic_stream as builder
from scripts.audio_debug.prepare_mic_stream import FILES, PACKAGE, PrepareError, prepare, validate_manifest


def vendor(tmp_path):
    root = tmp_path / "vendor"
    text = {
        FILES[0]: "#include <std_msgs/msg/int8.hpp>\n    bool handshake_completed_ = false;\n",
        FILES[1]: '    voice_words_pub = this->create_publisher<std_msgs::msg::String>("voice_words",10);\n',
        FILES[2]: '''        audio_buffer_.insert(audio_buffer_.end(), data, data + len);
    ServicePkg = audioPkg;
    stopPkg.mode = 0;
    if (process_result && last_ack_id_ == ServicePkg.sid) {}
    if (process_result && last_ack_id_ == ServicePkg.sid) {}
// Preserve a user's unrelated local edit: 调试注释
''',
        FILES[3]: "original vendor cmake\n",
        FILES[4]: "original vendor package.xml\n",
    }
    for name, data in text.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode())
    return root


def test_overlay_has_original_byte_snapshots_and_never_rewrites_vendor(tmp_path):
    source = vendor(tmp_path)
    original = {name: (source/name).read_bytes() for name in FILES}
    output = tmp_path / "overlay"
    report = prepare(source, output)
    assert {name: (source/name).read_bytes() for name in FILES} == original
    assert {name: (output/"vendor-original"/name).read_bytes() for name in FILES} == original
    assert (output/"vendor-original/COLCON_IGNORE").is_file()
    assert report["source_sha256"] == {n: hashlib.sha256(b).hexdigest() for n, b in original.items()}
    package = output / "src/evibot_mic_stream"
    assert "调试注释" in (package/FILES[2]).read_text(encoding="utf-8")
    cmake = (package/"CMakeLists.txt").read_text()
    assert "motion_control" not in cmake and "voice_control" not in cmake
    assert "add_executable(wheeltec_m2n" in cmake
    saved = json.loads((output/"source-manifest.json").read_text())
    assert not saved["vendor_source_modified"] and not saved["vendor_install_modified"]


def test_unrecognized_vendor_revision_fails_before_creating_output(tmp_path):
    source = vendor(tmp_path)
    (source/FILES[2]).write_text("new incompatible vendor implementation")
    with pytest.raises(PrepareError, match="vendor_source_anchor_mismatch"):
        prepare(source, tmp_path/"overlay")
    assert not (tmp_path/"overlay").exists()


def test_existing_overlay_cannot_be_overwritten(tmp_path):
    source = vendor(tmp_path)
    output = tmp_path/"overlay"
    output.mkdir()
    (output/"keep").write_bytes(b"existing build")
    with pytest.raises(PrepareError, match="new_separate_output_directory_required"):
        prepare(source, output)
    assert (output/"keep").read_bytes() == b"existing build"


def test_output_must_be_outside_vendor_tree(tmp_path):
    source = vendor(tmp_path)
    with pytest.raises(PrepareError, match="new_separate_output_directory_required"):
        prepare(source, source/"overlay")


def test_generated_package_passes_real_ros_manifest_validation(tmp_path):
    from catkin_pkg.package import parse_package
    output = tmp_path/"overlay"
    prepare(vendor(tmp_path), output)
    package = parse_package(str(output/"src/evibot_mic_stream/package.xml"), warnings=[])
    assert package.name == "evibot_mic_stream" and package.get_build_type() == "ament_cmake"


def test_original_invalid_email_is_rejected_by_real_validator():
    with pytest.raises(PrepareError, match="generated_package_manifest_invalid"):
        validate_manifest(PACKAGE.replace("dev@example.com", "dev@localhost"))


def test_invalid_generated_manifest_fails_before_snapshot_or_output(tmp_path, monkeypatch):
    source = vendor(tmp_path)
    monkeypatch.setattr(builder, "PACKAGE", PACKAGE.replace("dev@example.com", "dev@localhost"))
    with pytest.raises(PrepareError, match="generated_package_manifest_invalid"):
        prepare(source, tmp_path/"overlay")
    assert not (tmp_path/"overlay").exists()
