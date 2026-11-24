import json
from pathlib import Path

import pytest

from scripts.audio_debug.organize_robot_files import OrganizeError, organize


def test_preview_does_not_move_tools_or_touch_unrelated_files(tmp_path):
    (tmp_path / "evibot").mkdir()
    (tmp_path / "fresh_audio_check.sh").write_text("existing script")
    (tmp_path / "personal.txt").write_text("unrelated")
    result = organize(tmp_path)
    assert result["status"] == "planned"
    assert [m["name"] for m in result["moves"]] == ["fresh_audio_check.sh"]
    assert (tmp_path / "fresh_audio_check.sh").exists()
    assert not (tmp_path / "evibot/audio_debug").exists()


def test_apply_preserves_exact_bytes_and_a_relocation_journal(tmp_path):
    (tmp_path / "evibot").mkdir()
    content = b"#!/bin/bash\nprintf 'hello'\n"
    (tmp_path / "wake_word_check.sh").write_bytes(content)
    result = organize(tmp_path, apply=True, compatibility_links=False)
    assert result["status"] == "organized"
    assert not (tmp_path / "wake_word_check.sh").exists()
    assert (tmp_path / "evibot/audio_debug/wake_word_check.sh").read_bytes() == content
    journal = json.loads(Path(result["journal"]).read_text(encoding="utf-8"))
    assert journal["completed"] == ["wake_word_check.sh"]
    assert journal["credentials_touched"] is False and journal["recordings_touched"] is False


def test_conflict_is_detected_before_any_source_is_moved(tmp_path):
    target = tmp_path / "evibot/audio_debug"
    target.mkdir(parents=True)
    (tmp_path / "fresh_audio_check.sh").write_text("source")
    (tmp_path / "wake_word_check.sh").write_text("source")
    (target / "wake_word_check.sh").write_text("already here")
    with pytest.raises(OrganizeError, match="destination_already_exists"):
        organize(tmp_path, apply=True, compatibility_links=False)
    assert (tmp_path / "fresh_audio_check.sh").read_text() == "source"
    assert (target / "wake_word_check.sh").read_text() == "already here"


def test_rerun_does_not_overwrite_previous_archive(tmp_path):
    (tmp_path / "evibot").mkdir()
    (tmp_path / "fresh_audio_check.sh").write_text("preserved")
    organize(tmp_path, apply=True, compatibility_links=False)
    result = organize(tmp_path)
    assert result["moves"] == []
    assert (tmp_path / "evibot/audio_debug/fresh_audio_check.sh").read_text() == "preserved"
