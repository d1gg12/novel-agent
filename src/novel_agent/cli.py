"""Ordinary-terminal CLI for the local Codex-style EPUB reader."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.document import Document
from prompt_toolkit.styles import Style
from prompt_toolkit.utils import get_cwidth
from rich.console import Console
from rich.text import Text
from rich.theme import Theme

from .batching import MAX_CODE_LEVEL, MIN_CODE_LEVEL, ReadingBatch
from .errors import NovelAgentError
from .reader import ReaderSession
from .state import MAX_LINE_BUDGET, MIN_LINE_BUDGET, SaveOutcome


THEME = Theme(
    {
        "agent.action": "bold #d7d7d7",
        "agent.detail": "#8a8a8a",
        "agent.path": "#61afef",
        "agent.code": "#abb2bf",
        "agent.success": "bold #5fd787",
        "agent.worked": "#777777",
        "code.keyword": "bold #c678dd",
        "code.function": "#61afef",
        "code.string": "#98c379",
        "code.number": "#56b6c2",
        "code.operator": "#e5c07b",
        "code.comment": "italic #7f848e",
        "code.added": "#5fd787 on #10281b",
        "code.removed": "#ff7b72 on #32191d",
        "code.meta": "bold #56b6c2",
        "code.variable": "#61afef",
        "code.reference": "bold #56b6c2",
        "novel.heading": "bold #ffffff",
        "novel.quote": "italic #d7d7af",
        "novel.text": "#eeeeee",
        "info": "#87afd7",
        "warning": "bold #ffaf5f",
        "error": "bold #ff5f5f",
        "muted": "#8a8a8a",
        "input.history": "#e6e6e6 on #303030",
    }
)


HELP_LINES = (
    ("/novel <path>", "载入或切换 EPUB；带空格的路径可加引号"),
    ("/novelnext", "确认当前批次已读，保存进度并显示下一批"),
    ("/novelsetspeed <N>", "设置每批正文可见行数（5–100，默认 20）"),
    (
        "/novelsetcodelevel <N>",
        "设置伪代码密度（0 关闭、1 稀疏、2 均衡、3 密集）",
    ),
    ("/novelstatus", "显示书籍、章节、已确认进度和状态文件位置"),
    ("/novelreset", "连续执行两次，将当前书重置到开头"),
    ("/novelhelp", "显示这份本地命令说明"),
    ("/novelquit", "保存并退出"),
)

DEFAULT_MODEL_LABEL = "gpt-5.6-sol xhigh"
CODE_LEVEL_LABELS = {0: "关闭", 1: "稀疏", 2: "均衡", 3: "密集"}

PROMPT_STYLE = Style.from_dict(
    {
        # The empty selector styles the complete input window, including its
        # unused cells, so the prompt reads as one Codex-like gray box.
        "": "bg:#303030 #e6e6e6",
        "prompt": "bg:#303030 #d0d0d0 bold",
        "bottom-toolbar": "bg:#080808 #8f8f8f",
        "bottom-toolbar.text": "bg:#080808 #8f8f8f",
        "bottom-toolbar.model": "bg:#080808 #e5d89b bold",
        "bottom-toolbar.separator": "bg:#080808 #666666",
        "bottom-toolbar.cwd": "bg:#080808 #7fdc8a",
        "completion-menu.completion": "bg:#303030 #d8d8d8",
        "completion-menu.completion.current": "bg:#505050 #ffffff bold",
        "completion-menu.meta.completion": "bg:#262626 #8f8f8f",
        "completion-menu.meta.completion.current": "bg:#505050 #d0d0d0",
    }
)


class NovelCommandCompleter(Completer):
    """Show every local reader command as soon as '/' is typed."""

    def get_completions(self, document: Document, complete_event: object):
        before_cursor = document.text_before_cursor
        if not before_cursor.startswith("/") or any(char.isspace() for char in before_cursor):
            return
        for command, description in HELP_LINES:
            command_name = command.split(" ", 1)[0]
            if command_name.startswith(before_cursor.lower()):
                yield Completion(
                    command_name,
                    start_position=-len(before_cursor),
                    display=command_name,
                    display_meta=description,
                )


def parse_path_argument(argument: str) -> str:
    """Accept raw and Windows drag-and-drop quoted absolute paths."""

    value = argument.strip()
    if not value:
        raise ValueError("请提供 EPUB 路径，例如 /novel \"C:\\Books\\book.epub\"")
    if value[0] in {'"', "'"}:
        if len(value) < 2 or value[-1] != value[0]:
            raise ValueError("路径引号没有闭合。")
        value = value[1:-1]
    if not value:
        raise ValueError("EPUB 路径不能为空。")
    return value


class NovelAgentApp:
    def __init__(self, console: Console | None = None):
        self.console = console or Console(theme=THEME, highlight=False)
        self.session: ReaderSession | None = None
        self.reset_pending = False

    @property
    def terminal_width(self) -> int:
        return max(20, self.console.size.width)

    def print_banner(self) -> None:
        self.console.print("novel-agent", style="bold #87afd7")
        self.console.print(
            "Codex-style local reader · EPUB 正文仅在本机处理 · 不调用模型或网络",
            style="muted",
        )
        self.console.print("输入 /novelhelp 查看命令。", style="muted")

    def bottom_toolbar(self):
        return [
            ("class:bottom-toolbar.model", f"  {DEFAULT_MODEL_LABEL}"),
            ("class:bottom-toolbar.separator", " · "),
            ("class:bottom-toolbar.cwd", str(Path.cwd())),
        ]

    def create_prompt_session(
        self, *, prompt_input: object | None = None, prompt_output: object | None = None
    ) -> PromptSession[str]:
        return PromptSession[str](
            message=[("class:prompt", "› ")],
            completer=NovelCommandCompleter(),
            complete_while_typing=True,
            complete_in_thread=False,
            # Reserving rows here creates a permanent gap between the prompt
            # and toolbar even while completion is closed. Let the floating
            # menu expand only when '/' is actually typed.
            reserve_space_for_menu=0,
            style=PROMPT_STYLE,
            include_default_pygments_style=False,
            bottom_toolbar=self.bottom_toolbar,
            show_frame=False,
            erase_when_done=True,
            input=prompt_input,
            output=prompt_output,
        )

    def render_user_input(self, raw: str) -> None:
        """Persist a submitted prompt as a compact one-line history block."""

        content = f"› {raw}"
        target_width = max(1, self.terminal_width - 1)
        padding = max(1, target_width - get_cwidth(content))
        self.console.print(
            Text(f"{content}{' ' * padding}", style="input.history"),
            soft_wrap=True,
        )

    def render_batch(self, batch: ReadingBatch) -> None:
        self.console.print()
        for line in batch.lines:
            text = Text(line.text, style=line.style) if line.style else Text(line.text)
            for span in line.spans:
                text.stylize(span.style, span.start, span.end)
            # soft_wrap leaves wrapping to the real terminal. The planner uses
            # the same cell widths, including Chinese wide characters.
            self.console.print(text, soft_wrap=True)
        self.console.print()

    def _save_warning(self, outcome: SaveOutcome | None) -> None:
        if outcome is not None and not outcome.saved:
            self.console.print(
                f"⚠ 无法持久化进度：{outcome.error}。本次仍可阅读，但进度只保留在内存中。",
                style="warning",
            )

    def load_book(self, path_argument: str) -> bool:
        try:
            path = parse_path_argument(path_argument)
            candidate = ReaderSession.open(path, self.terminal_width)
        except (ValueError, NovelAgentError, OSError) as exc:
            self.console.print(f"本地读取失败：{exc}", style="error")
            return False

        if self.session is not None:
            previous_save = self.session.save()
            if not previous_save.saved:
                self.console.print(
                    f"切换前的书籍未能持久化进度：{previous_save.error}", style="warning"
                )
        self.session = candidate
        self.reset_pending = False
        self.console.print(f"已载入：{candidate.book.title}", style="info")
        self.console.print(f"本地文件：{candidate.book.path}", style="muted")
        for warning in candidate.load_warnings:
            self.console.print(f"⚠ {warning}", style="warning")
        self._save_warning(candidate.last_save)
        self.show_status(compact=True)
        if candidate.restore_blocked:
            return True
        if candidate.current_batch is not None:
            self.console.print("当前批次尚未确认；退出后会再次显示。", style="muted")
            self.render_batch(candidate.current_batch)
        else:
            self.console.print("这本书已经全部确认读完。", style="agent.success")
        return True

    def show_status(self, *, compact: bool = False) -> None:
        session = self.session
        if session is None:
            self.console.print("尚未载入 EPUB。使用 /novel <path> 开始。", style="warning")
            return
        chapter = session.book.chapters[session.current_chapter_index]
        self.console.print(f"书名：{session.book.title}")
        self.console.print(
            f"章节：{session.current_chapter_index + 1}/{len(session.book.chapters)} · {chapter.title}"
        )
        self.console.print(
            f"已确认进度：{session.confirmed_percent:.1f}% "
            f"({session.state.confirmed_position}/{len(session.book.units)} 个文本单元)"
        )
        self.console.print(f"每批正文可见行数：约 {session.state.line_budget} 行")
        code_level_status = (
            f"伪代码密度：{session.state.code_level} · "
            f"{CODE_LEVEL_LABELS[session.state.code_level]}"
        )
        if session.state.displayed_code_level != session.state.code_level:
            code_level_status += (
                f"（当前已显示批次仍为 {session.state.displayed_code_level} · "
                f"{CODE_LEVEL_LABELS[session.state.displayed_code_level]}）"
            )
        self.console.print(code_level_status)
        self.console.print(f"进度文件：{session.store.path}", style="muted")
        if session.current_batch is not None:
            self.console.print(
                f"未确认批次：单元 {session.current_batch.start + 1}–{session.current_batch.end}，"
                f"正文约 {session.current_batch.narrative_lines} 行；"
                f"含视觉模板共约 {session.current_batch.visible_lines} 行",
                style="muted",
            )
        if session.restore_blocked:
            self.console.print(
                "状态：EPUB 指纹冲突，未恢复也未覆盖原进度。", style="warning"
            )
        elif not compact:
            if session.last_save is not None and session.last_save.saved:
                self.console.print("状态：进度已在本地持久化。", style="agent.success")
            elif session.last_save is not None:
                self.console.print("状态：仅内存阅读，无法持久化。", style="warning")

    def show_help(self) -> None:
        self.console.print("本地阅读命令", style="bold #87afd7")
        for command, description in HELP_LINES:
            self.console.print(Text.assemble((f"  {command:<24}", "agent.code"), description))
        self.console.print(
            "普通文本和未知命令不会推进小说。Ctrl+C 会尝试安全保存后退出。",
            style="muted",
        )

    def next_batch(self) -> None:
        session = self.session
        if session is None:
            self.console.print("尚未载入 EPUB。使用 /novel <path> 开始。", style="error")
            return
        if session.restore_blocked:
            self.console.print(
                "EPUB 指纹与进度不一致，不能推进。请连续执行两次 /novelreset。",
                style="error",
            )
            return
        if session.current_batch is None:
            self.console.print("这本书已经全部确认读完。", style="agent.success")
            return
        batch, saved = session.advance(self.terminal_width)
        self._save_warning(saved)
        if batch is None:
            self.console.print("✓ 已确认最后一批；全书阅读完成。", style="agent.success")
        else:
            self.render_batch(batch)

    def set_speed(self, argument: str) -> None:
        if self.session is None:
            self.console.print("请先载入 EPUB。", style="error")
            return
        if self.session.restore_blocked:
            self.console.print(
                "EPUB 指纹与进度不一致，不能修改状态。请先连续执行两次 /novelreset。",
                style="error",
            )
            return
        try:
            value = int(argument.strip())
        except ValueError:
            self.console.print("用法：/novelsetspeed <5–100 的整数>", style="error")
            return
        if not MIN_LINE_BUDGET <= value <= MAX_LINE_BUDGET:
            self.console.print("行数必须在 5–100 之间。", style="error")
            return
        outcome = self.session.set_line_budget(value)
        self.console.print(
            f"已将下一批起的正文可见行数设置为约 {value} 行；"
            "伪代码和状态行不占用该额度，当前批次保持不变。",
            style="info",
        )
        self._save_warning(outcome)

    def set_code_level(self, argument: str) -> None:
        if self.session is None:
            self.console.print("请先载入 EPUB。", style="error")
            return
        if self.session.restore_blocked:
            self.console.print(
                "EPUB 指纹与进度不一致，不能修改状态。请先连续执行两次 /novelreset。",
                style="error",
            )
            return
        try:
            value = int(argument.strip())
        except ValueError:
            self.console.print("用法：/novelsetcodelevel <0–3 的整数>", style="error")
            return
        if not MIN_CODE_LEVEL <= value <= MAX_CODE_LEVEL:
            self.console.print("代码密度必须在 0–3 之间。", style="error")
            return
        outcome = self.session.set_code_level(value)
        self.console.print(
            f"已将下一批起的伪代码密度设置为 {value} · {CODE_LEVEL_LABELS[value]}；"
            "当前批次保持不变。",
            style="info",
        )
        self._save_warning(outcome)

    def reset(self) -> None:
        if self.session is None:
            self.console.print("请先载入 EPUB。", style="error")
            return
        if not self.reset_pending:
            self.reset_pending = True
            self.console.print(
                "重置会清除当前书籍的已确认进度。若确定，请再次执行 /novelreset；"
                "执行其他命令会取消确认。",
                style="warning",
            )
            return
        self.reset_pending = False
        batch, outcome = self.session.reset(self.terminal_width)
        self.console.print("已将当前书籍重置到开头。", style="info")
        self._save_warning(outcome)
        self.render_batch(batch)

    def quit(self, *, interrupted: bool = False) -> None:
        if self.session is None:
            self.console.print("已退出本地阅读器。", style="muted")
            return
        outcome = self.session.save()
        if outcome.saved:
            prefix = "收到中断信号，" if interrupted else ""
            self.console.print(f"{prefix}进度已安全保存到：{self.session.store.path}", style="info")
        else:
            self.console.print(
                f"退出时未能保存进度：{outcome.error}。未声称保存成功。", style="warning"
            )

    def handle_command(self, raw: str) -> bool:
        value = raw.strip()
        if not value:
            return True
        command, separator, argument = value.partition(" ")
        command = command.lower()
        argument = argument.strip() if separator else ""

        if command != "/novelreset":
            self.reset_pending = False
        if command == "/":
            self.show_help()
        elif command == "/novel":
            if not argument:
                self.console.print("用法：/novel <path>", style="error")
            else:
                self.load_book(argument)
        elif command == "/novelnext":
            if argument:
                self.console.print("/novelnext 不接受参数。", style="error")
            else:
                self.next_batch()
        elif command == "/novelsetspeed":
            self.set_speed(argument)
        elif command == "/novelsetcodelevel":
            self.set_code_level(argument)
        elif command == "/novelstatus":
            self.show_status()
        elif command == "/novelreset":
            if argument:
                self.console.print("/novelreset 不接受参数。", style="error")
            else:
                self.reset()
        elif command == "/novelhelp":
            self.show_help()
        elif command == "/novelquit":
            if argument:
                self.console.print("/novelquit 不接受参数。", style="error")
            else:
                self.quit()
                return False
        else:
            self.console.print(
                f"未知本地命令或输入：{command}。输入 /novelhelp 查看可用命令；阅读进度未推进。",
                style="error",
            )
        return True

    def run(self, initial_path: str | None = None) -> int:
        self.print_banner()
        if initial_path:
            self.load_book(initial_path)
        prompt = self.create_prompt_session()
        while True:
            try:
                raw = prompt.prompt()
            except KeyboardInterrupt:
                self.console.print()
                self.quit(interrupted=True)
                return 0
            except EOFError:
                self.console.print()
                self.quit()
                return 0
            if raw.strip():
                self.render_user_input(raw)
            if not self.handle_command(raw):
                return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="novel-agent",
        description="Codex-style local EPUB reader (no model calls, no network)",
    )
    parser.add_argument("epub", nargs="?", help="optional EPUB to load immediately")
    parser.add_argument("--version", action="version", version="novel-agent 0.1.0")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    app = NovelAgentApp()
    try:
        return app.run(args.epub)
    except NovelAgentError as exc:
        app.console.print(f"本地阅读器错误：{exc}", style="error")
        return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
