"""开机自启单元的行为约束测试。

这些 unit 一旦装错，症状是"开机后机器人不动/两套 Nav2 抢底盘/演示又用旧模型"，
所以把关键约束钉成测试：相机不能被 bringup 抢、demo 必须挂现役 stage2_v6、
类别顺序必须与模型清单一致、安装脚本不许顺手 start。
"""

from __future__ import annotations

import configparser
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SYSTEMD_DIR = REPO_ROOT / "scripts/systemd"
ROBOT_PREFIX = "/home/wheeltec/evibot/"
UNITS = ("evibot-bringup.service", "evibot-demo.service")
SCRIPTS = ("start_bringup.sh", "start_demo_autostart.sh", "wait_ros_ready.sh", "install_autostart.sh", "switch_map.sh")


def _read_unit(name: str) -> configparser.ConfigParser:
    # unit 里 Environment= 会重复出现，configparser 默认 strict 会直接报错
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.read(SYSTEMD_DIR / name, encoding="utf-8")
    return parser


def test_units_have_required_sections_and_repo_scripts_exist():
    for name in UNITS:
        parser = _read_unit(name)
        assert parser.has_section("Service"), f"{name} 缺 [Service]"
        assert parser.has_section("Install"), f"{name} 缺 [Install]"
        assert parser.get("Install", "WantedBy") == "default.target"
        assert parser.get("Service", "WorkingDirectory") == ROBOT_PREFIX.rstrip("/")

        joined = "\n".join(
            value for _, value in parser.items("Service") if value
        )
        for match in re.finditer(r"/home/wheeltec/evibot/(scripts/[\w./-]+|docs/[\w./-]+)", joined):
            assert (REPO_ROOT / match.group(1)).is_file(), f"{name} 引用了不存在的文件：{match.group(1)}"


def test_bringup_never_launches_camera_and_stops_children_gracefully():
    """Astra S 归语音服务；bringup 抢相机等于让语音和视觉一起瞎。"""
    script = (SYSTEMD_DIR / "start_bringup.sh").read_text(encoding="utf-8")
    assert "launch_camera:=false" in script
    assert "launch_nav2:=true" in script
    # ros2 launch 只认 SIGINT 才收子节点
    assert _read_unit("evibot-bringup.service").get("Service", "KillSignal") == "SIGINT"


def test_bringup_refuses_a_second_stack():
    """demo 的 Wants= 会拉起 bringup；手动栈在跑时必须退化成 no-op，不能双份控车。"""
    script = (SYSTEMD_DIR / "start_bringup.sh").read_text(encoding="utf-8")
    assert 'pgrep -f "bringup_s100_plus.launch.py"' in script
    assert "exit 0" in script


def test_voice_dropin_allows_retry():
    """启动脚本自己要求"稍后重试"，drop-in 不能把它钉成 Restart=no。"""
    conf = (SYSTEMD_DIR / "evibot-voice-restart.conf").read_text(encoding="utf-8")
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.read_string(conf)
    assert parser.get("Service", "Restart").lower() == "on-failure"
    assert parser.get("Service", "RestartSec").strip() == "10"
    assert parser.get("Unit", "StartLimitIntervalSec").strip() == "0"
    assert "start_voice_service.sh" in conf


def test_demo_stop_path_keeps_stop_latch_reachable():
    """systemctl stop 必须让启动器先打 /api/stop；整组 SIGTERM 会先杀死后端。"""
    service = _read_unit("evibot-demo.service")["Service"]
    assert service.get("KillMode", "").lower() == "mixed"
    assert service.get("KillSignal", "").upper() == "SIGTERM"
    assert int(service.get("TimeoutStopSec", "0")) >= 15


def test_demo_pins_current_model_strategy_and_model_class_order():
    """演示默认模型必须与冻结清单一致，否则又会跑回 stage1_v2（7 类、无 person_lying）。"""
    script = (SYSTEMD_DIR / "start_demo_autostart.sh").read_text(encoding="utf-8")
    assert "stage2_v6_rk3588_int8.rknn" in script
    assert 'strategy="${EVIBOT_STRATEGY:-belief_pomdp}"' in script
    assert "--conf-threshold 0.45" in script

    declared = re.search(r'^class_names="([^"]+)"', script, flags=re.M)
    assert declared, "start_demo_autostart.sh 未声明 class_names"
    wrapper_classes = [name for name in declared.group(1).split(",") if name]

    manifest = REPO_ROOT / "results/yolo_runs/stage2_v6/rknn_manifest.json"
    if manifest.is_file():
        model_classes = json.loads(manifest.read_text(encoding="utf-8"))["class_names"]
        assert wrapper_classes == model_classes, "自启单元的类别顺序与 rknn_manifest 不一致"


def test_robot_launcher_binds_lan_host_by_default():
    """真机入口须默认监听 0.0.0.0，确保同热点手机/电脑可直接访问 8088。"""
    launcher = (REPO_ROOT / "scripts/start_demo_robot.sh").read_text(encoding="utf-8")
    assert '--host "${EVIBOT_DEMO_HOST:-0.0.0.0}"' in launcher
    assert launcher.index("--host") < launcher.index('"$@"')


def test_installer_enables_without_starting():
    script = (SYSTEMD_DIR / "install_autostart.sh").read_text(encoding="utf-8")
    commands = [
        line.strip()
        for line in script.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    # 真正会被执行的 systemctl 调用：安装只允许 enable / daemon-reload / list-unit-files
    systemctl_calls = [line for line in commands if line.startswith("systemctl --user")]
    assert systemctl_calls, "安装脚本没有 systemctl 调用"
    for line in systemctl_calls:
        assert "enable" in line or "daemon-reload" in line or "list-unit-files" in line, line
        assert "--now" not in line, f"安装脚本不应启动服务：{line}"
    for name in UNITS:
        assert name in script


@pytest.mark.skipif(os.name == "nt", reason="Windows 上没有可比对的 bash（WSL/msys 语义不同）")
def test_shell_scripts_parse():
    bash = shutil.which("bash")
    assert bash, "车端应有 bash"
    for name in SCRIPTS:
        result = subprocess.run([bash, "-n", str(SYSTEMD_DIR / name)], capture_output=True, text=True)
        assert result.returncode == 0, f"{name} 语法错误：{result.stderr}"


def test_installer_supports_voice_dropin_check_and_flag():
    script = (SYSTEMD_DIR / "install_autostart.sh").read_text(encoding="utf-8")
    assert "evibot-voice-restart.conf" in script
    assert "evibot-voice.service.d/90-g4-tls-candidate.conf" in script
    assert "--with-voice-dropin" in script
    assert "cmp -s" in script
    assert "install -D -m 0644" in script


@pytest.mark.skipif(os.name == "nt", reason="Windows 上没有可比对的 bash（WSL/msys 语义不同）")
def test_installer_warns_and_installs_voice_dropin_without_starting(tmp_path):
    bash = shutil.which("bash")
    assert bash, "车端应有 bash"

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    systemctl_log = tmp_path / "systemctl.log"
    fake_systemctl = fake_bin / "systemctl"
    fake_systemctl.write_text(
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n" "$*" >> "{systemctl_log}"\n'
        "exit 0\n",
        encoding="utf-8",
    )
    fake_systemctl.chmod(0o755)

    xdg_config = tmp_path / "xdg_config"
    env = {
        **os.environ,
        "PATH": f"{fake_bin}:{os.environ.get('PATH', '')}",
        "XDG_CONFIG_HOME": str(xdg_config),
        "XDG_RUNTIME_DIR": str(tmp_path / "runtime"),
        "EVIBOT_REPO": str(REPO_ROOT),
    }
    installer = str(SYSTEMD_DIR / "install_autostart.sh")
    dst_dropin = xdg_config / "systemd/user/evibot-voice.service.d/90-g4-tls-candidate.conf"
    src_dropin = SYSTEMD_DIR / "evibot-voice-restart.conf"

    # 1. 缺失 drop-in：默认只发警告，不安装也不启动
    res_missing = subprocess.run([bash, installer], capture_output=True, text=True, env=env)
    assert res_missing.returncode == 0, res_missing.stderr
    assert "[WARN]" in res_missing.stderr
    assert "install -D -m 0644" in res_missing.stderr
    assert "90-g4-tls-candidate.conf" in res_missing.stderr
    assert not dst_dropin.exists()

    # 2. 过期 drop-in：发警告且不覆写
    dst_dropin.parent.mkdir(parents=True, exist_ok=True)
    dst_dropin.write_text("[Service]\nRestart=no\n", encoding="utf-8")
    res_outdated = subprocess.run([bash, installer], capture_output=True, text=True, env=env)
    assert res_outdated.returncode == 0, res_outdated.stderr
    assert "[WARN]" in res_outdated.stderr
    assert "install -D -m 0644" in res_outdated.stderr
    assert "Restart=no" in dst_dropin.read_text(encoding="utf-8")

    # 3. 显式传入 --with-voice-dropin：安装且与仓库一致，仍不 start/restart
    res_with = subprocess.run([bash, installer, "--with-voice-dropin"], capture_output=True, text=True, env=env)
    assert res_with.returncode == 0, res_with.stderr
    assert "[WARN]" not in res_with.stderr
    assert dst_dropin.read_bytes() == src_dropin.read_bytes()

    # 4. 已对齐后默认重跑：无警告
    res_ok = subprocess.run([bash, installer], capture_output=True, text=True, env=env)
    assert res_ok.returncode == 0, res_ok.stderr
    assert "[WARN]" not in res_ok.stderr

    logged = systemctl_log.read_text(encoding="utf-8").splitlines()
    assert logged
    for entry in logged:
        assert not any(tok in entry.split() for tok in ("start", "restart", "--now")), f"不应启动/重启服务：{entry}"
