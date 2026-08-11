from __future__ import annotations

from io import StringIO
from pathlib import Path

from rich.console import Console
from prompt_toolkit.document import Document
from prompt_toolkit.input import DummyInput
from prompt_toolkit.output import DummyOutput

from novel_agent.cli import (
    DEFAULT_MODEL_LABEL,
    HELP_LINES,
    NovelAgentApp,
    NovelCommandCompleter,
    PROMPT_STYLE,
    THEME,
    parse_path_argument,
)

from helpers import create_epub


def make_app(width: int = 60) -> tuple[NovelAgentApp, StringIO]:
    output = StringIO()
    console = Console(
        file=output,
        width=width,
        theme=THEME,
        color_system=None,
        force_terminal=False,
        highlight=False,
    )
    return NovelAgentApp(console), output


def test_windows_and_drag_drop_path_parsing() -> None:
    assert parse_path_argument(r'"C:\Books\My Book.epub"') == r"C:\Books\My Book.epub"
    assert parse_path_argument(r"'F:\小说\书.epub'") == r"F:\小说\书.epub"
    assert parse_path_argument(r"F:\Books\My Book.epub") == r"F:\Books\My Book.epub"


def test_load_status_and_unknown_input_does_not_advance(tmp_path: Path) -> None:
    epub = create_epub(tmp_path / "command book.epub")
    app, output = make_app()
    assert app.handle_command(f'/novel "{epub}"')
    assert app.session is not None
    confirmed = app.session.state.confirmed_position
    displayed = app.session.state.displayed_end

    assert app.handle_command("hello agent")

    assert app.session.state.confirmed_position == confirmed
    assert app.session.state.displayed_end == displayed
    text = output.getvalue()
    assert "已载入" in text
    assert "未知本地命令" in text
    assert "不调用模型或网络" not in text  # banner, not load, owns this declaration


def test_next_advances_and_speed_bounds_are_enforced(tmp_path: Path) -> None:
    epub = create_epub(
        tmp_path / "many.epub",
        ["".join(f"<p>第{i}句。</p>" for i in range(50))],
    )
    app, output = make_app(40)
    app.load_book(str(epub))
    assert app.session is not None and app.session.current_batch is not None
    old_end = app.session.current_batch.end

    app.handle_command("/novelsetspeed 4")
    assert app.session.state.line_budget == 20
    app.handle_command("/novelsetspeed 35")
    assert app.session.state.line_budget == 35
    app.handle_command("/novelnext")

    assert app.session.state.confirmed_position == old_end
    assert "5–100" in output.getvalue()


def test_code_level_command_enforces_range_and_persists_target(tmp_path: Path) -> None:
    epub = create_epub(tmp_path / "code-command.epub")
    app, output = make_app()
    app.load_book(str(epub))
    assert app.session is not None

    app.handle_command("/novelsetcodelevel 4")
    assert app.session.state.code_level == 2
    app.handle_command("/novelsetcodelevel 3")

    assert app.session.state.code_level == 3
    assert app.session.state.displayed_code_level == 2
    assert "代码密度必须在 0–3" in output.getvalue()


def test_reset_requires_two_consecutive_commands(tmp_path: Path) -> None:
    epub = create_epub(tmp_path / "reset.epub")
    app, _ = make_app()
    app.load_book(str(epub))
    assert app.session is not None
    app.handle_command("/novelnext")
    progressed = app.session.state.confirmed_position
    assert progressed > 0

    app.handle_command("/novelreset")
    assert app.session.state.confirmed_position == progressed
    app.handle_command("/novelstatus")  # cancels the pending confirmation
    app.handle_command("/novelreset")
    assert app.session.state.confirmed_position == progressed
    app.handle_command("/novelreset")
    assert app.session.state.confirmed_position == 0


def test_help_and_missing_book_errors_are_local(tmp_path: Path) -> None:
    app, output = make_app()
    app.handle_command("/novelhelp")
    app.handle_command(f"/novel {tmp_path / 'missing.epub'}")

    text = output.getvalue()
    assert "/novelnext" in text
    assert "本地读取失败" in text
    assert "找不到" in text and "EPUB" in text


def test_slash_lists_commands_and_submitting_slash_shows_help() -> None:
    completer = NovelCommandCompleter()
    completions = list(completer.get_completions(Document("/"), object()))
    app, output = make_app()

    assert [item.text for item in completions] == [
        command.split(" ", 1)[0] for command, _ in HELP_LINES
    ]
    assert app.handle_command("/")
    assert "/novelnext" in output.getvalue()


def test_prompt_toolbar_uses_default_model_and_current_directory() -> None:
    app, _ = make_app()
    toolbar = "".join(fragment for _, fragment in app.bottom_toolbar())

    assert DEFAULT_MODEL_LABEL == "gpt-5.6-sol xhigh"
    assert DEFAULT_MODEL_LABEL in toolbar
    assert str(Path.cwd()) in toolbar


def test_prompt_session_has_compact_gray_input_and_bottom_toolbar() -> None:
    app, _ = make_app()
    session = app.create_prompt_session(
        prompt_input=DummyInput(), prompt_output=DummyOutput()
    )
    default_style = PROMPT_STYLE.get_attrs_for_style_str("")

    assert isinstance(session.completer, NovelCommandCompleter)
    assert session.reserve_space_for_menu == 0
    assert session.show_frame is False
    assert session.app.erase_when_done is True
    assert session.bottom_toolbar == app.bottom_toolbar
    assert default_style.bgcolor == "303030"


def test_submitted_input_is_rendered_as_compact_gray_history() -> None:
    app, output = make_app(width=40)

    app.render_user_input("/novelnext")

    rendered = output.getvalue()
    assert rendered.startswith("› /novelnext")
    assert rendered.count("\n") == 1


def test_quit_reports_real_save_result(tmp_path: Path) -> None:
    epub = create_epub(tmp_path / "quit.epub")
    app, output = make_app()
    app.load_book(str(epub))

    assert app.handle_command("/novelquit") is False
    assert "进度已安全保存" in output.getvalue()
