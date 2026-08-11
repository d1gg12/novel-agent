from __future__ import annotations

import json
from pathlib import Path
import socket
import subprocess
from unittest.mock import patch

from novel_agent.reader import ReaderSession
from novel_agent.state import ProgressStore, SaveOutcome, progress_path_for
from novel_agent.templates import TEMPLATE_VERSION

from helpers import create_epub


def test_initial_batch_is_saved_as_displayed_but_unconfirmed(tmp_path: Path) -> None:
    epub = create_epub(tmp_path / "book.epub")
    session = ReaderSession.open(str(epub), 80)
    state_path = progress_path_for(epub)
    payload = json.loads(state_path.read_text(encoding="utf-8"))

    assert session.current_batch is not None
    assert payload["confirmed_position"] == 0
    assert payload["displayed_start"] == 0
    assert payload["displayed_end"] == session.current_batch.end
    assert payload["epub_fingerprint"] == session.book.fingerprint
    assert payload["code_level"] == 2
    assert payload["displayed_code_level"] == 2


def test_direct_exit_does_not_confirm_and_reopen_repeats_batch(tmp_path: Path) -> None:
    epub = create_epub(tmp_path / "repeat.epub")
    first = ReaderSession.open(str(epub), 80)
    assert first.current_batch is not None
    original_lines = [
        line.text for line in first.current_batch.lines if line.style != "agent.worked"
    ]
    original_end = first.current_batch.end
    first.save()

    reopened = ReaderSession.open(str(epub), 30)
    assert reopened.state.confirmed_position == 0
    assert reopened.current_batch is not None
    assert reopened.current_batch.end == original_end
    assert [
        line.text for line in reopened.current_batch.lines if line.style != "agent.worked"
    ] == original_lines


def test_next_confirms_current_and_records_new_unconfirmed_batch(tmp_path: Path) -> None:
    bodies = ["<h1>章</h1>" + "".join(f"<p>第{i}句。</p>" for i in range(40))]
    epub = create_epub(tmp_path / "advance.epub", bodies)
    session = ReaderSession.open(str(epub), 50)
    assert session.current_batch is not None
    previous_end = session.current_batch.end

    following, saved = session.advance(25)
    payload = json.loads(progress_path_for(epub).read_text(encoding="utf-8"))

    assert saved.saved
    assert payload["confirmed_position"] == previous_end
    assert following is not None
    assert payload["displayed_start"] == previous_end
    assert payload["displayed_end"] == following.end
    assert following.visible_lines >= session.state.line_budget or following.end > previous_end


def test_speed_persists_but_does_not_change_current_batch(tmp_path: Path) -> None:
    epub = create_epub(tmp_path / "speed.epub")
    session = ReaderSession.open(str(epub), 80)
    assert session.current_batch is not None
    old_end = session.current_batch.end

    result = session.set_line_budget(55)
    reopened = ReaderSession.open(str(epub), 80)

    assert result.saved
    assert session.current_batch.end == old_end
    assert reopened.current_batch is not None and reopened.current_batch.end == old_end
    assert reopened.state.line_budget == 55


def test_older_visual_template_state_migrates_without_losing_progress(tmp_path: Path) -> None:
    epub = create_epub(tmp_path / "visual-upgrade.epub")
    original = ReaderSession.open(str(epub), 80)
    assert original.current_batch is not None
    displayed_end = original.current_batch.end
    state_path = progress_path_for(epub)
    payload = json.loads(state_path.read_text(encoding="utf-8"))
    payload["template_version"] = 1
    payload.pop("code_level")
    payload.pop("displayed_code_level")
    state_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    migrated = ReaderSession.open(str(epub), 80)
    saved_payload = json.loads(state_path.read_text(encoding="utf-8"))

    assert migrated.state.confirmed_position == 0
    assert migrated.current_batch is not None
    assert migrated.current_batch.end == displayed_end
    assert saved_payload["template_version"] == TEMPLATE_VERSION
    assert saved_payload["code_level"] == 2
    assert saved_payload["displayed_code_level"] == 2


def test_code_level_persists_and_applies_only_to_next_batch(tmp_path: Path) -> None:
    body = "".join(f"<p>正文第 {index} 句。</p>" for index in range(80))
    epub = create_epub(tmp_path / "code-level.epub", [body])
    session = ReaderSession.open(str(epub), 80)
    assert session.current_batch is not None
    original_end = session.current_batch.end
    original_code_lines = sum(
        line.style == "agent.code" for line in session.current_batch.lines
    )

    saved = session.set_code_level(3)
    reopened = ReaderSession.open(str(epub), 80)

    assert saved.saved
    assert reopened.current_batch is not None
    assert reopened.current_batch.end == original_end
    assert reopened.state.code_level == 3
    assert reopened.state.displayed_code_level == 2
    assert sum(line.style == "agent.code" for line in reopened.current_batch.lines) == original_code_lines

    next_batch, advanced = reopened.advance(80)
    assert advanced.saved and next_batch is not None
    assert reopened.state.displayed_code_level == 3


def test_corrupt_state_is_backed_up_then_reader_starts_at_zero(tmp_path: Path) -> None:
    epub = create_epub(tmp_path / "corrupt-state.epub")
    state_path = progress_path_for(epub)
    state_path.write_text("{ broken", encoding="utf-8")

    session = ReaderSession.open(str(epub), 80)

    assert session.state.confirmed_position == 0
    assert session.load_warnings
    backups = list(tmp_path.glob("corrupt-state.novel-agent.json.corrupt-*.bak"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == "{ broken"
    assert json.loads(state_path.read_text(encoding="utf-8"))["confirmed_position"] == 0


def test_modified_epub_blocks_restore_without_overwriting_progress(tmp_path: Path) -> None:
    epub = create_epub(tmp_path / "changed.epub", ["<p>原文。</p>"])
    first = ReaderSession.open(str(epub), 80)
    original_state = progress_path_for(epub).read_bytes()
    create_epub(epub, ["<p>改文。</p>"])

    changed = ReaderSession.open(str(epub), 80)

    assert changed.restore_blocked
    assert changed.current_batch is None
    assert progress_path_for(epub).read_bytes() == original_state


def test_modified_epub_with_fewer_units_is_conflict_not_corruption(tmp_path: Path) -> None:
    original_body = "".join(f"<p>原文{i}。</p>" for i in range(40))
    epub = create_epub(tmp_path / "shortened.epub", [original_body])
    ReaderSession.open(str(epub), 80)
    state_path = progress_path_for(epub)
    original_state = state_path.read_bytes()
    create_epub(epub, ["<p>新版。</p>"])

    changed = ReaderSession.open(str(epub), 80)

    assert changed.restore_blocked
    assert state_path.read_bytes() == original_state
    assert not list(tmp_path.glob("shortened.novel-agent.json.corrupt-*.bak"))


def test_fingerprint_conflict_refuses_speed_write(tmp_path: Path) -> None:
    epub = create_epub(tmp_path / "locked-speed.epub", ["<p>旧版。</p>"])
    ReaderSession.open(str(epub), 80)
    state_path = progress_path_for(epub)
    original_state = state_path.read_bytes()
    create_epub(epub, ["<p>新版。</p>"])
    changed = ReaderSession.open(str(epub), 80)

    outcome = changed.set_line_budget(60)

    assert not outcome.saved
    assert changed.state.line_budget == 20
    assert state_path.read_bytes() == original_state
    save = changed.save()
    assert not save.saved
    assert progress_path_for(epub).read_bytes() == original_state


def test_reset_after_fingerprint_conflict_replaces_state_with_new_fingerprint(tmp_path: Path) -> None:
    epub = create_epub(tmp_path / "reset-changed.epub", ["<p>原文。</p>"])
    ReaderSession.open(str(epub), 80)
    create_epub(epub, ["<p>改文。</p>"])
    changed = ReaderSession.open(str(epub), 80)

    batch, saved = changed.reset(80)
    payload = json.loads(progress_path_for(epub).read_text(encoding="utf-8"))

    assert saved.saved
    assert not changed.restore_blocked
    assert batch.start == 0
    assert payload["epub_fingerprint"] == changed.book.fingerprint


def test_save_failure_allows_in_memory_advance_without_claiming_persistence(tmp_path: Path) -> None:
    epub = create_epub(tmp_path / "readonly.epub")
    session = ReaderSession.open(str(epub), 80)
    assert session.current_batch is not None
    previous_end = session.current_batch.end
    with patch.object(session.store, "save", return_value=SaveOutcome(False, "permission denied")):
        _, outcome = session.advance(80)

    assert not outcome.saved
    assert session.state.confirmed_position == previous_end


def test_existing_progress_checks_writability_when_loaded(tmp_path: Path) -> None:
    epub = create_epub(tmp_path / "probe-readonly.epub")
    ReaderSession.open(str(epub), 80)
    with patch.object(
        ProgressStore, "save", return_value=SaveOutcome(False, "directory is read-only")
    ):
        reopened = ReaderSession.open(str(epub), 80)

    assert reopened.current_batch is not None
    assert reopened.last_save == SaveOutcome(False, "directory is read-only")


def test_complete_flow_never_uses_network_or_subprocess(tmp_path: Path) -> None:
    epub = create_epub(tmp_path / "private.epub")
    with patch.object(socket, "socket", side_effect=AssertionError("network attempted")), patch.object(
        subprocess, "Popen", side_effect=AssertionError("subprocess attempted")
    ), patch.object(subprocess, "run", side_effect=AssertionError("subprocess attempted")):
        session = ReaderSession.open(str(epub), 80)
        while session.current_batch is not None:
            session.advance(80)
        session.save()

    assert session.finished
    assert session.state.confirmed_position == len(session.book.units)


def test_atomic_save_leaves_no_temporary_files(tmp_path: Path) -> None:
    epub = create_epub(tmp_path / "atomic.epub")
    session = ReaderSession.open(str(epub), 80)
    session.set_line_budget(30)

    assert progress_path_for(epub).exists()
    assert not list(tmp_path.glob(".atomic.novel-agent.json.*.tmp"))
