"""Restore the exact previous unit only when the current file still matches ours."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

if __package__:
    from .install_unified_voice_service import UNIT, atomic_write, digest
else:
    from install_unified_voice_service import UNIT, atomic_write, digest


def find_receipt(target, backup_root):
    if target.is_symlink() or not target.is_file():
        raise ValueError("当前服务文件不是本次安装的普通文件，未覆盖")
    current = digest(target.read_bytes())
    matches = []
    for path in backup_root.glob("v11-*/receipt.json"):
        if path.is_symlink() or path.parent.is_symlink():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if (data.get("schema_version") == "voice-service-install-v1"
                    and data.get("unit") == str(target) and data.get("installed_sha256") == current):
                matches.append((path, data))
        except (OSError, ValueError, AttributeError):
            continue
    if not matches:
        raise ValueError("当前服务与安装记录不符，未覆盖用户后续改动")
    path, data = max(matches, key=lambda item: item[0].stat().st_mtime)
    if data.get("backup") is None:
        old = None
    else:
        backup = path.parent/"previous.service"
        if backup.is_symlink() or str(backup) != data["backup"]:
            raise ValueError("备份位置不符，未恢复")
        old = backup.read_bytes()
        if digest(old) != data.get("previous_sha256"):
            raise ValueError("备份摘要不符，未恢复")
    return data, old


def restore(target, backup_root, run=subprocess.run):
    data, old = find_receipt(target, backup_root)
    run(["systemctl", "--user", "stop", UNIT], check=True, timeout=35)
    if digest(target.read_bytes()) != data["installed_sha256"]:
        raise ValueError("停止期间服务文件已变化，未覆盖")
    run(["systemctl", "--user", "disable", UNIT], check=True, timeout=10)
    if old is None: target.unlink()
    else: atomic_write(target, old)
    run(["systemctl", "--user", "daemon-reload"], check=True, timeout=10)
    previous = data.get("previous_enabled")
    if previous in {"enabled", "enabled-runtime"}:
        flags = ["--runtime"] if previous == "enabled-runtime" else []
        run(["systemctl", "--user", "enable", *flags, UNIT], check=True, timeout=10)
    return previous


def main(argv=None):
    parser = argparse.ArgumentParser(description="恢复安装前服务；默认预览，不启动旧程序")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    target = Path.home()/".config/systemd/user"/UNIT
    backups = Path.home()/".config/evibot/service-backups"
    try:
        data, _ = find_receipt(target, backups)
        if not args.apply:
            print("可恢复安装前服务；原启用状态："+str(data.get("previous_enabled")))
            print("加 --apply 执行恢复；仍不自动启动旧程序。")
            return 0
        if not sys.platform.startswith("linux"):
            raise ValueError("请在机器人 Linux 上恢复")
        previous = restore(target, backups)
        print("已恢复原服务文件及启用状态："+str(previous)+"；未自动启动旧程序。")
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "本地文件或 systemctl 操作失败"
        print("恢复未完成："+reason, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
