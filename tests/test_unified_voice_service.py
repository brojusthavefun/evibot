"""Boot deployment preserves the exact tested application and the previous unit."""

import json
from pathlib import Path, PurePosixPath
import subprocess
from types import SimpleNamespace

import pytest

from scripts.audio_debug import install_unified_voice_service as deploy
from scripts.audio_debug.restore_unified_voice_service import find_receipt, restore
from scripts.audio_debug import verify_boot_release as verify


def accepted(command, **kwargs):
    return SimpleNamespace(returncode=0, stdout="", stderr="")


def test_boot_unit_calls_service_entry_instead_of_foreground_is_active_guard():
    text = deploy.unit_text(PurePosixPath('/home/test/boot helper'), PurePosixPath('/home/test/v11'),
                            PurePosixPath('/home/test/overlay'), PurePosixPath('/home/test/vad'))
    assert 'ExecStart=/bin/bash "/home/test/boot helper/start_voice_service.sh"' in text
    assert 'WorkingDirectory=%h\n' in text and 'WorkingDirectory="' not in text
    assert 'RestartPreventExitStatus=2 3' in text and 'KillMode=mixed' in text
    assert all(word not in text for word in ['API_KEY', 'sudo', 'base.launch', 'cmd_vel', 'start_voice_controller.sh'])


def test_install_validates_first_backs_up_and_never_enables_or_starts(tmp_path):
    target = tmp_path/'user'/deploy.UNIT
    target.parent.mkdir(); target.write_bytes(b'original working unit\n')
    calls = []

    def run(command, **kw):
        calls.append(command)
        if command[0] == 'systemd-analyze':
            assert target.read_bytes() == b'original working unit\n'
            assert Path(command[-1]).read_bytes() == b'verified new unit\n'
        return accepted(command, **kw)

    receipt = deploy.install(target, 'verified new unit\n', tmp_path/'backups', 'disabled', run)
    data = json.loads(receipt.read_text())
    assert Path(data['backup']).read_bytes() == b'original working unit\n'
    assert target.read_bytes() == b'verified new unit\n'
    assert calls[-1] == ['systemctl', '--user', 'daemon-reload']
    assert not any('start' in c or 'enable' in c for c in calls)
    assert deploy.install(target, 'verified new unit\n', tmp_path/'backups', 'disabled', run) is None


def test_invalid_unit_never_replaces_or_backs_up_existing_target(tmp_path):
    target = tmp_path/deploy.UNIT
    target.write_bytes(b'old')
    with pytest.raises(ValueError, match='systemd'):
        deploy.install(target, 'bad', tmp_path/'backups', 'disabled',
                       lambda *a, **k: SimpleNamespace(returncode=1))
    assert target.read_bytes() == b'old' and not (tmp_path/'backups').exists()


@pytest.mark.parametrize('error', [subprocess.CalledProcessError(1, 'systemctl'), OSError('fixture command missing')])
def test_reload_failure_restores_original_contents(tmp_path, error):
    target = tmp_path/deploy.UNIT; target.write_bytes(b'old')

    def run(command, **kw):
        if command[0] == 'systemctl':
            raise error
        return accepted(command, **kw)

    with pytest.raises(ValueError, match='已恢复'):
        deploy.install(target, 'new', tmp_path/'backups', 'disabled', run)
    assert target.read_bytes() == b'old'


def test_restore_checks_our_installed_digest_before_stopping_anything(tmp_path):
    target = tmp_path/deploy.UNIT; target.write_bytes(b'old')
    deploy.install(target, 'new', tmp_path/'backups', 'disabled', accepted)
    target.write_bytes(b'user changed later')
    with pytest.raises(ValueError, match='不符'):
        restore(target, tmp_path/'backups', lambda *a, **kw: pytest.fail('systemctl called'))
    assert target.read_bytes() == b'user changed later'


def test_restore_preserves_backup_and_previous_disabled_state_without_starting(tmp_path):
    target = tmp_path/deploy.UNIT; target.write_bytes(b'old')
    receipt = deploy.install(target, 'new', tmp_path/'backups', 'disabled', accepted)
    calls = []
    assert restore(target, tmp_path/'backups', lambda c, **kw: calls.append(c)) == 'disabled'
    assert target.read_bytes() == b'old' and receipt.exists()
    assert calls == [['systemctl', '--user', 'stop', deploy.UNIT],
                     ['systemctl', '--user', 'disable', deploy.UNIT],
                     ['systemctl', '--user', 'daemon-reload']]


def test_modified_backup_is_rejected_before_restore(tmp_path):
    target = tmp_path/deploy.UNIT; target.write_bytes(b'old')
    receipt = deploy.install(target, 'new', tmp_path/'backups', 'disabled', accepted)
    (receipt.parent/'previous.service').write_bytes(b'changed backup')
    with pytest.raises(ValueError, match='摘要'):
        restore(target, tmp_path/'backups', lambda *a, **kw: pytest.fail('systemctl called'))
    assert target.read_bytes() == b'new'


def test_deployment_rejects_changed_field_tested_code_before_service_use(tmp_path):
    release, overlay, assets = (tmp_path/name for name in ('v11', 'overlay', 'vad'))
    release.mkdir(); (release/'tested.pyz').write_bytes(b'tested bytes')
    required = [overlay/'source-manifest.json', overlay/'install/evibot_mic_stream/lib/evibot_mic_stream/wheeltec_m2n',
                assets/'runtime/onnxruntime/__init__.py', assets/'runtime/numpy/__init__.py']
    for path in required:
        path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(b'test')
    required[1].chmod(0o700)
    model = assets/'models/silero_vad.onnx'
    model.parent.mkdir(); model.write_bytes(b'fixture')
    expected = {'tested.pyz': verify.sha256_file(release/'tested.pyz')}
    # The first guard must reject application changes without reaching model validation.
    (release/'tested.pyz').write_bytes(b'changed')
    with pytest.raises(ValueError, match='field_tested_v11_file_missing_or_changed'):
        verify.verify_release(release, overlay, assets, expected)
