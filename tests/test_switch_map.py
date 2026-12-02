"""一键切图与清单切换脚本 (`scripts/switch_map.py`) 单元测试。"""

from pathlib import Path
import pytest

from scripts import switch_map


def _write_map_pair(directory: Path, stem: str) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    pgm = directory / f"{stem}.pgm"
    pgm.write_bytes(b"P5\n2 2\n255\n\xff\xff\xff\xff")
    yml = directory / f"{stem}.yaml"
    yml.write_text(
        f"image: {pgm.name}\nmode: trinary\nresolution: 0.05\norigin: [0.0, 0.0, 0]\n",
        encoding="utf-8",
    )
    return yml, pgm


def _write_checklist(path: Path, coord_status: str = "amcl_calibrated") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "- id: T1\n"
        "  target_id: floor_obstacles\n"
        f"  coord_status: {coord_status}\n"
        "  pose: {x: 1.0, y: 0.2, theta: 0.0}\n"
        "  alt_views: []\n",
        encoding="utf-8",
    )
    return path


def test_switch_map_dorm_writes_consistent_dropins(tmp_path: Path, monkeypatch):
    repo = tmp_path / "repo"
    xdg = tmp_path / "xdg"
    _write_map_pair(repo / "maps", "dorm_map")
    _write_checklist(repo / "data/checklist_dorm.yaml", coord_status="amcl_calibrated")

    monkeypatch.setenv("EVIBOT_REPO", str(repo))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    monkeypatch.setattr(switch_map, "_run_systemctl", lambda args, dry_run=False: 0)

    rc = switch_map.main(["dorm"])
    assert rc == 0

    bringup_dropin = xdg / "systemd/user/evibot-bringup.service.d/50-active-map.conf"
    demo_dropin = xdg / "systemd/user/evibot-demo.service.d/50-active-map.conf"
    assert bringup_dropin.is_file()
    assert demo_dropin.is_file()

    b_env = switch_map._read_dropin_env(bringup_dropin)
    d_env = switch_map._read_dropin_env(demo_dropin)
    assert Path(b_env["EVIBOT_MAP_PATH"]) == (repo / "maps/dorm_map.yaml").resolve()
    assert Path(d_env["EVIBOT_MAP_PATH"]) == (repo / "maps/dorm_map.yaml").resolve()
    assert Path(d_env["EVIBOT_CHECKLIST_PATH"]) == (repo / "data/checklist_dorm.yaml").resolve()

    assert switch_map.main(["status"]) == 0


def test_switch_map_blocks_uncalibrated_checklist_by_default(tmp_path: Path, monkeypatch, capsys):
    repo = tmp_path / "repo"
    xdg = tmp_path / "xdg"
    _write_map_pair(repo / "maps", "venue_map")
    _write_checklist(repo / "data/checklist_venue.yaml", coord_status="placeholder_pending_slam_map")

    monkeypatch.setenv("EVIBOT_REPO", str(repo))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    monkeypatch.setattr(switch_map, "_run_systemctl", lambda args, dry_run=False: 0)

    rc = switch_map.main(["venue"])
    assert rc == 2
    assert "placeholder" in capsys.readouterr().err
    assert not (xdg / "systemd/user/evibot-bringup.service.d/50-active-map.conf").exists()

    rc_allow = switch_map.main(["venue", "--allow-uncalibrated"])
    assert rc_allow == 0
    assert (xdg / "systemd/user/evibot-demo.service.d/50-active-map.conf").is_file()


def test_switch_map_rejects_missing_pgm_image(tmp_path: Path, monkeypatch):
    repo = tmp_path / "repo"
    xdg = tmp_path / "xdg"
    (repo / "maps").mkdir(parents=True)
    (repo / "maps/venue_map.yaml").write_text(
        "image: missing_venue.pgm\nresolution: 0.05\norigin: [0.0, 0.0, 0]\n",
        encoding="utf-8",
    )
    _write_checklist(repo / "data/checklist_venue.yaml", coord_status="amcl_calibrated")

    monkeypatch.setenv("EVIBOT_REPO", str(repo))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))

    rc = switch_map.main(["venue"])
    assert rc == 2
    assert not (xdg / "systemd/user/evibot-bringup.service.d/50-active-map.conf").exists()


def test_switch_map_restart_order_and_reset(tmp_path: Path, monkeypatch):
    repo = tmp_path / "repo"
    xdg = tmp_path / "xdg"
    _write_map_pair(repo / "maps", "custom_map")
    _write_checklist(repo / "data/checklist_custom.yaml", coord_status="amcl_calibrated")

    calls = []

    def fake_systemctl(args, dry_run=False):
        calls.append(list(args))
        return 0

    monkeypatch.setenv("EVIBOT_REPO", str(repo))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    monkeypatch.setattr(switch_map, "_run_systemctl", fake_systemctl)

    rc = switch_map.main(
        ["--map", "maps/custom_map.yaml", "--checklist", "data/checklist_custom.yaml", "--restart"]
    )
    assert rc == 0
    assert calls == [
        ["daemon-reload"],
        ["stop", "evibot-demo.service"],
        ["restart", "evibot-bringup.service"],
        ["start", "evibot-demo.service"],
    ]

    calls.clear()
    rc_reset = switch_map.main(["reset"])
    assert rc_reset == 0
    assert calls == [["daemon-reload"]]
    assert not (xdg / "systemd/user/evibot-bringup.service.d/50-active-map.conf").exists()
    assert not (xdg / "systemd/user/evibot-demo.service.d/50-active-map.conf").exists()


def test_switch_map_dry_run_writes_nothing(tmp_path: Path, monkeypatch):
    repo = tmp_path / "repo"
    xdg = tmp_path / "xdg"
    _write_map_pair(repo / "maps", "dorm_map")
    _write_checklist(repo / "data/checklist_dorm.yaml", coord_status="amcl_calibrated")

    monkeypatch.setenv("EVIBOT_REPO", str(repo))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))

    rc = switch_map.main(["dorm", "--dry-run", "--restart"])
    assert rc == 0
    assert not xdg.exists()
