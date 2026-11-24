#!/usr/bin/env python3
"""Preview or archive explicitly named robot debug tools; never reads credentials."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import time
import uuid

NAMES = (
    "omni_probe.pyz", "omni_assistant.pyz", "omni_wake_assistant.pyz",
    "fresh_audio_check.sh", "wake_word_check.sh", "start_wake_assistant.sh",
    "organize_robot_files.py",
)


class OrganizeError(RuntimeError):
    pass


def organize(home, apply=False, compatibility_links=True):
    home = Path(home).resolve()
    repo = home / "evibot"
    target = repo / "audio_debug"
    if not repo.is_dir() or not target.resolve().is_relative_to(repo.resolve()):
        raise OrganizeError("robot_repo_missing_or_target_outside_repo")
    if not repo.resolve().is_relative_to(home):
        raise OrganizeError("robot_repo_outside_home")
    moves = []
    for name in NAMES:
        source, destination = home / name, target / name
        if source.is_symlink():
            if source.resolve() == destination.resolve() and destination.is_file():
                continue
            raise OrganizeError("unexpected_source_symlink:" + name)
        if not source.exists():
            continue
        if not source.is_file() or source.stat().st_size > 5 * 1024 * 1024:
            raise OrganizeError("unexpected_source_file:" + name)
        if destination.exists() or destination.is_symlink():
            raise OrganizeError("destination_already_exists:" + name)
        moves.append({"name": name, "from": str(source), "to": str(destination),
                      "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                      "home_compatibility_link": compatibility_links and name.endswith(".pyz")})
    result = {"schema_version": "audio-debug-organization-v1", "target": str(target),
              "status": "planned", "moves": moves, "credentials_touched": False,
              "recordings_touched": False, "completed": []}
    if not apply:
        return result
    target.mkdir(mode=0o700, exist_ok=True)
    journal = target / ("organization-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
                        + "-" + uuid.uuid4().hex[:8] + ".json")

    def save():
        pending = journal.with_suffix(".json.tmp")
        pending.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        pending.replace(journal)

    result["status"] = "started"
    save()
    try:
        for item in moves:
            source, destination = Path(item["from"]), Path(item["to"])
            source.rename(destination)
            try:
                if item["home_compatibility_link"]:
                    source.symlink_to(destination)
            except OSError:
                destination.rename(source)
                raise
            result["completed"].append(item["name"])
            save()
        result["status"] = "organized"
        save()
    except OSError:
        result["status"] = "partial_error"
        save()
        raise OrganizeError("organization_failed_see_journal") from None
    result["journal"] = str(journal)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="整理机器人家目录中已知音频调试文件，默认只预览")
    parser.add_argument("--apply", action="store_true", help="执行迁移；保留 pyz 兼容链接和迁移日志")
    args = parser.parse_args(argv)
    try:
        if args.apply and os.name != "posix":
            raise OrganizeError("apply_only_on_linux_robot")
        print(json.dumps(organize(Path.home(), args.apply), ensure_ascii=False, indent=2))
        return 0
    except (OrganizeError, OSError):
        print("整理未完成：检查目标冲突、文件权限或迁移日志；没有覆盖已有文件。")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
