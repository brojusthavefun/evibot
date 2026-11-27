"""Prepare/replace one stopped user unit, with private backup and rollback receipt.

--apply installs + daemon-reload only. enable/start remain explicit user commands.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

if __package__:
    from .install_voice_service import quote_unit
    from .verify_boot_release import verify_release
else:
    from install_voice_service import quote_unit
    from verify_boot_release import verify_release

UNIT = "evibot-voice.service"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unit_text(helper, release, overlay, assets):
    command = " ".join(quote_unit(p, command=True) for p in (
        helper/"start_voice_service.sh", release, overlay, assets))
    return f"""# V11 field-tested application; no credentials in this file.
[Unit]
Description=EviBot unified wake and inspection voice controller
StartLimitIntervalSec=180
StartLimitBurst=6

[Service]
Type=simple
WorkingDirectory=%h
ExecStart=/bin/bash {command}
Environment=PYTHONUNBUFFERED=1
Environment=PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
UMask=0077
Restart=on-failure
RestartSec=10
RestartPreventExitStatus=2 3
SuccessExitStatus=130 143
KillMode=mixed
TimeoutStopSec=25
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
"""


def atomic_write(target, data):
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".voice-unit-", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            os.chmod(name, 0o600)
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(name, target)
    finally:
        if os.path.exists(name): os.unlink(name)


def install(target, text, backup_root, previous_enabled, run=subprocess.run):
    """Use native systemd verification before replacing any existing unit."""
    if target.is_symlink():
        raise ValueError("同名服务为链接，未覆盖")
    old = target.read_bytes() if target.exists() else None
    new = text.encode("utf-8")
    if old == new:
        run(["systemctl", "--user", "daemon-reload"], check=True, timeout=10)
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="voice-verify-", dir=target.parent) as folder:
        candidate = Path(folder)/UNIT
        candidate.write_bytes(new)
        checked = run(["systemd-analyze", "--user", "verify", str(candidate)],
                      capture_output=True, text=True, timeout=15)
        if checked.returncode:
            raise ValueError("systemd 语法验证失败，旧服务未改动")
    backup_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    backup_root.chmod(0o700)
    folder = backup_root/("v11-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-"+uuid.uuid4().hex[:8])
    folder.mkdir(mode=0o700)
    if old is not None:
        with (folder/"previous.service").open("xb") as f: f.write(old)
        (folder/"previous.service").chmod(0o600)
    receipt = {"schema_version": "voice-service-install-v1", "unit": str(target),
               "installed_sha256": digest(new), "previous_sha256": digest(old) if old is not None else None,
               "previous_enabled": previous_enabled, "backup": str(folder/"previous.service") if old is not None else None,
               "created_at": datetime.now(timezone.utc).isoformat()}
    receipt_path = folder/"receipt.json"
    with receipt_path.open("x", encoding="utf-8") as f:
        json.dump(receipt, f, ensure_ascii=False, indent=2)
    receipt_path.chmod(0o600)
    if target.is_symlink() or (target.read_bytes() if target.exists() else None) != old:
        raise ValueError("服务文件在安装期间发生变化，未覆盖")
    atomic_write(target, new)
    try:
        run(["systemctl", "--user", "daemon-reload"], check=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        if target.read_bytes() == new:
            if old is None: target.unlink()
            else: atomic_write(target, old)
        raise ValueError("daemon-reload 失败，已恢复原服务文件") from None
    return receipt_path


def main(argv=None):
    parser = argparse.ArgumentParser(description="安装 V11 用户服务；备份旧配置，不自动 start/enable")
    debug = Path.home()/"evibot/audio_debug"
    parser.add_argument("--release", type=Path, default=debug/"voice-controller-v11")
    parser.add_argument("--overlay", type=Path, default=debug/"mic-stream-20261125_225923-R3HJJA/overlay")
    parser.add_argument("--assets", type=Path, default=debug/"vad-test-v4")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    helper = Path(__file__).resolve().parent
    release, overlay, assets = (p.resolve() for p in (args.release, args.overlay, args.assets))
    try:
        expected = json.loads((helper/"frozen-v11.json").read_text(encoding="utf-8"))["files"]
        verify_release(release, overlay, assets, expected)
        text = unit_text(helper, release, overlay, assets)
        target = Path.home()/".config/systemd/user"/UNIT
        if not args.apply:
            print(text)
            print("预览目标："+str(target)+"；本次未写入或启动。")
            return 0
        if not sys.platform.startswith("linux"):
            raise ValueError("请在机器人 Linux 上安装")
        manager = subprocess.run(["systemctl", "--user", "is-system-running"], capture_output=True, text=True, timeout=10)
        if manager.stdout.strip() not in {"running", "degraded"}:
            raise ValueError("用户服务管理器不可用，未安装")
        active = subprocess.run(["systemctl", "--user", "is-active", UNIT], capture_output=True, text=True, timeout=10)
        if active.stdout.strip() not in {"inactive", "failed", "unknown"}:
            raise ValueError("请先停止旧语音服务和前台程序，未安装")
        for port in ("/dev/wheeltec_mic", "/dev/wheeltec_mic_virtual"):
            occupied = subprocess.run(["fuser", "-s", port], capture_output=True, timeout=5)
            if occupied.returncode == 0:
                raise ValueError("麦克风仍被占用，未安装")
            if occupied.returncode != 1:
                raise ValueError("无法核对麦克风占用，未安装")
        enabled = subprocess.run(["systemctl", "--user", "is-enabled", UNIT], capture_output=True, text=True, timeout=10)
        previous = enabled.stdout.strip() if target.exists() else "not-found"
        if previous not in {"enabled", "enabled-runtime", "disabled", "static", "indirect", "not-found"}:
            raise ValueError("旧服务启用状态未知，未安装")
        receipt = install(target, text, Path.home()/".config/evibot/service-backups", previous)
        print("服务配置已安装；仍未启动、仍未 enable。")
        if receipt is not None: print("备份与恢复记录："+str(receipt))
        else: print("内容相同，保留已有备份。")
        print("下一步：systemctl --user enable --now evibot-voice")
        return 0
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "本地文件或 systemctl 检查失败"
        print("安装未完成："+reason+"；未执行 start/enable。", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
