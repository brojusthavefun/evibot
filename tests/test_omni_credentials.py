"""Credential persistence uses fake keys only and never calls cloud services."""

import json
import os
import stat
from types import SimpleNamespace

import pytest

from scripts.audio_debug import omni_probe as probe


@pytest.fixture
def config_path(tmp_path, monkeypatch):
    path = tmp_path / "private-config" / "omni.json"
    monkeypatch.setattr(probe, "credentials_file", lambda: path)
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    monkeypatch.delenv("DASHSCOPE_WORKSPACE_ID", raising=False)
    return path


def test_saved_pair_is_automatically_reused_without_prompts(config_path, monkeypatch):
    probe.save_credentials("workspace-test", "fake-test-api-key")
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("prompted again"))
    monkeypatch.setattr(probe.getpass, "getpass", lambda *a: pytest.fail("prompted again"))
    assert probe.resolve_credentials() == ("workspace-test", "fake-test-api-key")
    if os.name == "posix":
        assert stat.S_IMODE(config_path.stat().st_mode) == 0o600
        assert stat.S_IMODE(config_path.parent.stat().st_mode) == 0o700


def test_setup_update_keeps_one_valid_file_and_no_temporary_secret_copy(config_path):
    probe.save_credentials("workspace-old", "fake-old-api-key")
    probe.save_credentials("workspace-new", "fake-new-api-key")
    assert probe.load_saved_credentials() == ("workspace-new", "fake-new-api-key")
    assert sorted(p.name for p in config_path.parent.iterdir()) == ["omni.json"]


def test_failed_atomic_update_keeps_previous_valid_credentials(config_path, monkeypatch):
    probe.save_credentials("workspace-old", "fake-old-api-key")
    original = config_path.read_bytes()

    def fail(*args):
        raise OSError("simulated disk failure")

    monkeypatch.setattr(probe.os, "replace", fail)
    with pytest.raises(OSError):
        probe.save_credentials("workspace-new", "fake-new-api-key")
    assert config_path.read_bytes() == original
    assert sorted(p.name for p in config_path.parent.iterdir()) == ["omni.json"]


def test_complete_environment_pair_can_override_saved_pair(config_path, monkeypatch):
    probe.save_credentials("workspace-old", "fake-old-api-key")
    monkeypatch.setenv("DASHSCOPE_WORKSPACE_ID", "workspace-new")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "fake-new-api-key")
    assert probe.resolve_credentials() == ("workspace-new", "fake-new-api-key")


@pytest.mark.parametrize("name", ["DASHSCOPE_WORKSPACE_ID", "DASHSCOPE_API_KEY"])
def test_incomplete_environment_cannot_mix_two_accounts(config_path, monkeypatch, name):
    probe.save_credentials("workspace-old", "fake-old-api-key")
    monkeypatch.setenv(name, "new-value")
    with pytest.raises(probe.ProbeError, match="credentials_environment_pair_required"):
        probe.resolve_credentials()


@pytest.mark.parametrize("mode,owner", [(0o100644, 1000), (0o100640, 1000),
                                       (0o100600, 2000), (0o040700, 1000)])
def test_linux_rejects_public_wrong_owner_or_nonregular_secret_file(mode, owner):
    with pytest.raises(probe.ProbeError, match="credentials_file_requires_owner_only_access"):
        probe.check_private_file(SimpleNamespace(st_mode=mode, st_uid=owner), 1000)
    probe.check_private_file(SimpleNamespace(st_mode=0o100600, st_uid=1000), 1000)


@pytest.mark.parametrize("data", ["not json", "[]", "{}", json.dumps({
    "schema_version": "omni-credentials-v1", "region": "cn-beijing",
    "workspace_id": "bad.host", "api_key": "fake-test-api-key"})])
def test_malformed_saved_config_does_not_expose_secret_values(config_path, data):
    config_path.parent.mkdir()
    config_path.write_text(data, encoding="utf-8")
    if os.name == "posix":
        config_path.chmod(0o600)
    with pytest.raises(probe.ProbeError) as caught:
        probe.load_saved_credentials()
    assert "fake-test-api-key" not in str(caught.value)


@pytest.mark.parametrize("key", ["", "short", "secret with spaces", "fake-key\nheader", None])
def test_invalid_key_is_never_persisted(config_path, key):
    with pytest.raises(probe.ProbeError, match="api_key_invalid_or_missing"):
        probe.save_credentials("workspace-test", key)
    assert not config_path.exists()


def test_config_status_command_never_prints_key_or_creates_audio_results(config_path, capsys, monkeypatch):
    probe.save_credentials("workspace-test", "fake-test-api-key")
    monkeypatch.setattr(probe, "ask_omni", lambda *a, **k: pytest.fail("network called"))
    assert probe.main(["--check-config"]) == 0
    output = capsys.readouterr().out
    assert "workspace-test" in output and "fake-test-api-key" not in output
    assert "未联网" in output


def test_missing_saved_config_has_actionable_error(config_path, capsys):
    assert probe.main(["--check-config"]) == 2
    assert "saved_credentials_missing_run_setup" in capsys.readouterr().out
