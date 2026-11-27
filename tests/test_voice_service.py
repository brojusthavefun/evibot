"""The unit has no credentials and cannot clobber a different existing service."""

from pathlib import Path, PurePosixPath
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from scripts.audio_debug import install_voice_service as installer


def test_unit_uses_existing_assets_and_ordered_group_cleanup():
    text = installer.unit_text(PurePosixPath('/home/test/audio release'),
                               PurePosixPath('/home/test/overlay'), PurePosixPath('/home/test/vad'))
    assert 'ExecStart=/bin/bash "/home/test/audio release/start_wake_assistant.sh" "--continuous"' in text
    assert 'WorkingDirectory=%h\n' in text
    assert 'WorkingDirectory="' not in text
    assert 'KillMode=mixed\n' in text and 'TimeoutStopSec=25\n' in text
    assert 'RestartPreventExitStatus=2 3\n' in text
    assert all(x not in text for x in ['API_KEY', 'Workspace', 'ExecStop=', 'sudo', 'base.launch', 'cmd_vel'])


def test_unit_paths_cannot_expand_specifiers_or_environment():
    assert installer.quote_unit('/a%u/$KEY/"x"', command=True) == '"/a%%u/$$KEY/\\"x\\""'
    assert installer.quote_unit('/a/$KEY') == '"/a/$KEY"'
    with pytest.raises(ValueError):
        installer.quote_unit('/a\nExecStart=/bin/false')


def test_installer_is_idempotent_and_preserves_conflicting_file_and_symlink(tmp_path):
    target = tmp_path/'user/evibot-voice.service'
    assert installer.write_unit(target, 'first\n')
    assert not installer.write_unit(target, 'first\n')
    with pytest.raises(ValueError):
        installer.write_unit(target, 'different\n')
    assert target.read_bytes() == b'first\n'


def test_installer_rejects_link_even_when_contents_match(tmp_path):
    original = tmp_path/'original'
    original.write_text('first\n')
    target = tmp_path/'link'
    try:
        target.symlink_to(original)
    except OSError:
        pytest.skip('symlink privilege not available')
    with pytest.raises(ValueError):
        installer.write_unit(target, 'first\n')
    assert target.is_symlink() and original.read_text() == 'first\n'


def test_real_systemd_verify_failure_prevents_install_and_preserves_existing_unit(tmp_path, monkeypatch):
    target = tmp_path / 'user' / installer.UNIT_NAME
    installer.write_unit(target, 'existing\n')

    def reject(command, **kwargs):
        assert command[:3] == ['systemd-analyze', '--user', 'verify']
        assert Path(command[3]).read_text() == 'invalid candidate\n'
        return SimpleNamespace(returncode=1, stderr='path is not absolute')

    monkeypatch.setattr(installer.subprocess, 'run', reject)
    with pytest.raises(ValueError, match='path is not absolute'):
        installer.install_unit(target, 'invalid candidate\n')
    assert target.read_text() == 'existing\n'
    assert list(target.parent.iterdir()) == [target]


def test_verified_candidate_is_installed_only_after_parser_success(tmp_path, monkeypatch):
    target = tmp_path / 'user' / installer.UNIT_NAME

    def approve(command, **kwargs):
        assert not target.exists()
        assert Path(command[3]).read_text() == 'verified candidate\n'
        return SimpleNamespace(returncode=0, stderr='')

    monkeypatch.setattr(installer.subprocess, 'run', approve)
    assert installer.install_unit(target, 'verified candidate\n')
    assert target.read_text() == 'verified candidate\n'


def test_shell_term_unwinds_client_before_stopping_owned_driver(tmp_path):
    # Run the actual launcher's lifecycle functions under Bash, with fake children.
    # No ROS, systemd, audio devices, cloud, or real credentials are used.
    bash = shutil.which('bash')
    git_bash = Path('C:/Program Files/Git/bin/bash.exe')
    if git_bash.is_file():
        bash = str(git_bash)
    if not bash:
        pytest.skip('Bash unavailable')
    launcher = Path(__file__).resolve().parents[1]/'scripts/audio_debug/start_wake_assistant.sh'
    source = launcher.read_text(encoding='utf-8')
    prefix = source.split('audio_debug_dir=', 1)[0]
    # A child ignores INT like a non-interactive shell job; the bounded driver
    # fallback must still close it. The client TERM handler checks driver liveness.
    harness = prefix + r'''
audio_chat_continuous=true
audio_chat_dir="$PWD"
timeout() { kill -0 "$audio_chat_driver_pid" && printf 'stop-service\n' >> order.log; }
bash -c 'trap "echo driver-stopped >> order.log; exit" TERM; while :; do sleep 0.1; done' &
audio_chat_driver_pid=$!
export fixture_driver_pid="$audio_chat_driver_pid"
bash -c 'trap '\''kill -0 "$fixture_driver_pid" && echo client-stopped >> order.log; exit'\'' TERM; echo ready > ready; while :; do sleep 0.1; done' &
audio_chat_client_pid=$!
fixture_wrapper_pid=$$
(while [[ ! -f ready ]]; do sleep 0.05; done; kill -TERM "$fixture_wrapper_pid") &
wait "$audio_chat_client_pid"
'''
    script = tmp_path/'lifecycle.sh'
    script.write_text(harness, encoding='utf-8', newline='\n')
    proc = subprocess.run([bash, str(script)], cwd=tmp_path, capture_output=True, text=True, timeout=15)
    assert proc.returncode == 143, proc.stdout + proc.stderr
    assert (tmp_path/'order.log').read_text().splitlines() == [
        'client-stopped', 'stop-service', 'driver-stopped']


def test_child_does_not_inherit_controller_lock_but_parent_keeps_its_lease(tmp_path):
    bash = str(Path('C:/Program Files/Git/bin/bash.exe')) if Path('C:/Program Files/Git/bin/bash.exe').is_file() else shutil.which('bash')
    if not bash:
        pytest.skip('Bash unavailable')
    launcher = Path(__file__).resolve().parents[1]/'scripts/audio_debug/start_wake_assistant.sh'
    prefix = launcher.read_text(encoding='utf-8').split('audio_debug_dir=', 1)[0]
    harness = prefix + r'''
exec {audio_chat_lock_fd}>parent-lease
inherited_fd="$audio_chat_lock_fd"
# Control: an ordinary exec descendant can see the descriptor.
bash -c '[[ -e /dev/fd/$1 ]]' -- "$inherited_fd"
(
    close_inherited_voice_lock
    # A Bash redirection probe can itself reuse descriptor 10 to save stdout.
    # Inspect from an exec descendant instead, like a ROS CLI daemon would.
    exec bash -c '[[ ! -e /dev/fd/$1 ]]' -- "$inherited_fd"
)
# The child closed only its copy. Our descriptor is still usable.
printf 'parent-kept-lease\n' >&"$audio_chat_lock_fd"
'''
    script = tmp_path/'lease.sh'
    script.write_text(harness, encoding='utf-8', newline='\n')
    done = subprocess.run([bash, str(script)], cwd=tmp_path, capture_output=True, text=True, timeout=10)
    assert done.returncode == 0, done.stdout+done.stderr
    assert (tmp_path/'parent-lease').read_text().strip() == 'parent-kept-lease'
