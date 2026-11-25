#!/usr/bin/env python3
"""Copy and patch the verified pure mic sources into a new build-only overlay.

Never writes to wheeltec_ros2 or its installed executables. All anchors are
checked before creating the new output; originals and a diff accompany it.
"""

import argparse
import difflib
import hashlib
import json
from pathlib import Path


class PrepareError(RuntimeError):
    pass


FILES = ("include/wheeltec_m2n.h", "src/wheeltec_m2n.cpp", "src/ros2_service_m2n.cpp",
         "CMakeLists.txt", "package.xml")


def replace_once(text, anchor, replacement):
    if text.count(anchor) != 1:
        raise PrepareError("vendor_source_anchor_mismatch")
    return text.replace(anchor, replacement, 1)


def patched_sources(original):
    result = {name: data.decode("utf-8").replace("\r\n", "\n") for name, data in original.items()}
    header = result[FILES[0]]
    header = replace_once(header, "#include <std_msgs/msg/int8.hpp>",
                          "#include <std_msgs/msg/int8.hpp>\n#include <std_msgs/msg/u_int8_multi_array.hpp>\n#include <mutex>")
    header = replace_once(header, "    bool handshake_completed_ = false;",
                          "    bool handshake_completed_ = false;\n"
                          "    rclcpp::Publisher<std_msgs::msg::UInt8MultiArray>::SharedPtr audio_chunks_pub_;")
    result[FILES[0]] = header
    cpp = result[FILES[1]]
    anchor = '    voice_words_pub = this->create_publisher<std_msgs::msg::String>("voice_words",10);'
    cpp = replace_once(cpp, anchor, anchor + '''

    // EviBot debug overlay: emit the same bytes appended to the raw buffer.
    if (this->declare_parameter<bool>("publish_audio_chunks", false)) {
        audio_chunks_pub_ = this->create_publisher<std_msgs::msg::UInt8MultiArray>(
            "audio_chunks", rclcpp::QoS(100).reliable().durability_volatile());
    }
''')
    result[FILES[1]] = cpp
    service = result[FILES[2]]
    anchor = "        audio_buffer_.insert(audio_buffer_.end(), data, data + len);"
    service = replace_once(service, anchor, anchor + '''
        if (audio_chunks_pub_) {
            std_msgs::msg::UInt8MultiArray chunk;
            chunk.data.assign(data, data + len);
            audio_chunks_pub_->publish(chunk);
        }''')
    # These local flags must correspond to the command currently being sent.
    service = replace_once(service, "    ServicePkg = audioPkg;",
                            "    ServicePkg = audioPkg;\n    process_result = false;")
    anchor = "    stopPkg.mode = 0;"
    service = replace_once(service, anchor,
                            anchor + "\n    ServicePkg = stopPkg;\n    process_result = false;")
    if service.count("if (process_result && last_ack_id_ == ServicePkg.sid)") != 2:
        raise PrepareError("vendor_ack_anchor_mismatch")
    service = service.replace("if (process_result && last_ack_id_ == ServicePkg.sid)",
                              'if (process_result && last_ack_id_ == ServicePkg.sid && device_message == "success")')
    result[FILES[2]] = service
    return {name: result[name].encode("utf-8") for name in FILES[:3]}


CMAKE = '''cmake_minimum_required(VERSION 3.8)
project(evibot_mic_stream)
set(CMAKE_CXX_STANDARD 14)
find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(std_msgs REQUIRED)
find_package(serial REQUIRED)
find_package(wheeltec_mic_msg REQUIRED)
find_library(JSONCPP_LIBRARY NAMES jsoncpp REQUIRED)
add_executable(wheeltec_m2n src/wheeltec_m2n.cpp src/ros2_service_m2n.cpp)
target_include_directories(wheeltec_m2n PRIVATE include)
ament_target_dependencies(wheeltec_m2n rclcpp std_msgs serial wheeltec_mic_msg)
target_link_libraries(wheeltec_m2n ${JSONCPP_LIBRARY})
install(TARGETS wheeltec_m2n RUNTIME DESTINATION lib/${PROJECT_NAME})
ament_package()
'''

PACKAGE = '''<?xml version="1.0"?>
<package format="3">
  <name>evibot_mic_stream</name><version>0.0.1</version>
  <description>Local audio debug overlay using preserved vendor mic sources.</description>
  <maintainer email="dev@example.com">EviBot</maintainer>
  <license>Vendor sources retain their original copyright and license</license>
  <buildtool_depend>ament_cmake</buildtool_depend>
  <depend>rclcpp</depend><depend>std_msgs</depend><depend>serial</depend>
  <depend>wheeltec_mic_msg</depend><depend>libjsoncpp-dev</depend>
  <export><build_type>ament_cmake</build_type></export>
</package>
'''


def validate_manifest(xml):
    """Use the same package validator as ament before any output is created."""
    try:
        from catkin_pkg.package import InvalidPackage, parse_package_string
    except ImportError:
        raise PrepareError("catkin_pkg_required_for_manifest_validation") from None
    try:
        package = parse_package_string(xml, warnings=[])
    except InvalidPackage:
        raise PrepareError("generated_package_manifest_invalid") from None
    if package.name != "evibot_mic_stream" or package.get_build_type() != "ament_cmake":
        raise PrepareError("generated_package_manifest_invalid")


def prepare(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    if output.exists() or output == source or source in output.parents or output in source.parents:
        raise PrepareError("new_separate_output_directory_required")
    validate_manifest(PACKAGE)
    original = {}
    for name in FILES:
        path = source / name
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 1024 * 1024:
            raise PrepareError("vendor_source_unreadable_or_too_large")
        original[name] = path.read_bytes()
    patched = patched_sources(original)
    # Recheck before writing the snapshot. Never patch a source that changed mid-read.
    if any((source / name).read_bytes() != data for name, data in original.items()):
        raise PrepareError("vendor_source_changed_during_read")
    output.mkdir(parents=True, exist_ok=False)
    backup = output / "vendor-original"
    package = output / "src/evibot_mic_stream"
    for name, data in original.items():
        path = backup / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    # The preserved package.xml must not be discovered as a second source package.
    (backup / "COLCON_IGNORE").write_bytes(b"")
    for name, data in {**patched, "CMakeLists.txt": CMAKE.encode(), "package.xml": PACKAGE.encode()}.items():
        path = package / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    patch = "".join("".join(difflib.unified_diff(
        original[name].decode("utf-8").splitlines(keepends=True), data.decode("utf-8").splitlines(keepends=True),
        fromfile="vendor/"+name, tofile="overlay/"+name)) for name, data in patched.items())
    (output / "vendor-overlay.diff").write_text(patch, encoding="utf-8")
    report = {"schema_version": "mic-stream-overlay-v1", "source": str(source),
              "output": str(output), "vendor_source_modified": False,
              "vendor_install_modified": False, "built": False,
              "source_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in original.items()},
              "patched_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in patched.items()},
              "topic": "/audio_probe/audio_chunks", "format": "circle6-8ch-pcm16le-16000",
              "stream_enabled_by_default": False, "hardware_validation": "pending"}
    (output / "source-manifest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="复制纯麦克风源码并准备独立编译目录；原厂文件保持原字节")
    parser.add_argument("--source", type=Path,
                        default=Path.home()/"wheeltec_ros2/src/wheeltec_mic/wheeltec_mic_ros2")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(prepare(args.source, args.output), ensure_ascii=False, indent=2))
        return 0
    except (OSError, UnicodeError, PrepareError) as exc:
        code = str(exc) if isinstance(exc, PrepareError) else "source_or_output_io_error"
        print(json.dumps({"error_code": code}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
