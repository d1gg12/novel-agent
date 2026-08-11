"""Atomic, book-adjacent progress persistence."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import uuid

from .batching import DEFAULT_CODE_LEVEL, MAX_CODE_LEVEL, MIN_CODE_LEVEL
from .epub import Book
from .templates import TEMPLATE_VERSION


STATE_FORMAT = "novel-agent-progress"
STATE_VERSION = 1
DEFAULT_LINE_BUDGET = 20
MIN_LINE_BUDGET = 5
MAX_LINE_BUDGET = 100


@dataclass(slots=True)
class ProgressState:
    format: str
    version: int
    template_version: int
    epub_fingerprint: str
    book_title: str
    confirmed_position: int
    displayed_start: int
    displayed_end: int
    chapter_index: int
    line_budget: int
    code_level: int
    displayed_code_level: int

    @classmethod
    def fresh(
        cls,
        book: Book,
        line_budget: int = DEFAULT_LINE_BUDGET,
        code_level: int = DEFAULT_CODE_LEVEL,
    ) -> "ProgressState":
        return cls(
            STATE_FORMAT,
            STATE_VERSION,
            TEMPLATE_VERSION,
            book.fingerprint,
            book.title,
            0,
            0,
            0,
            0,
            line_budget,
            code_level,
            code_level,
        )


@dataclass(frozen=True, slots=True)
class LoadOutcome:
    state: ProgressState
    existed: bool
    fingerprint_mismatch: bool = False
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SaveOutcome:
    saved: bool
    error: str | None = None


def progress_path_for(book_path: Path) -> Path:
    return book_path.with_name(f"{book_path.stem}.novel-agent.json")


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _parse_state(payload: object, book: Book) -> ProgressState:
    if not isinstance(payload, dict):
        raise ValueError("根节点不是 JSON 对象")
    required = {
        "format",
        "version",
        "template_version",
        "epub_fingerprint",
        "book_title",
        "confirmed_position",
        "displayed_start",
        "displayed_end",
        "chapter_index",
        "line_budget",
    }
    missing = required.difference(payload)
    if missing:
        raise ValueError(f"缺少字段：{', '.join(sorted(missing))}")
    if payload["format"] != STATE_FORMAT or payload["version"] != STATE_VERSION:
        raise ValueError("状态格式版本不受支持")
    if (
        not _is_int(payload["template_version"])
        or payload["template_version"] < 1
        or payload["template_version"] > TEMPLATE_VERSION
    ):
        raise ValueError("视觉模板版本不兼容")
    integer_fields = (
        "confirmed_position",
        "displayed_start",
        "displayed_end",
        "chapter_index",
        "line_budget",
    )
    if any(not _is_int(payload[field]) for field in integer_fields):
        raise ValueError("位置或行数设置不是整数")
    confirmed = payload["confirmed_position"]
    displayed_start = payload["displayed_start"]
    displayed_end = payload["displayed_end"]
    if not 0 <= confirmed <= len(book.units):
        raise ValueError("已确认位置超出书籍范围")
    if displayed_start != confirmed:
        raise ValueError("当前批次起点与已确认位置不一致")
    if not displayed_start <= displayed_end <= len(book.units):
        raise ValueError("当前批次终点超出书籍范围")
    if not MIN_LINE_BUDGET <= payload["line_budget"] <= MAX_LINE_BUDGET:
        raise ValueError("行数设置超出允许范围")
    code_level = payload.get("code_level", DEFAULT_CODE_LEVEL)
    displayed_code_level = payload.get("displayed_code_level", code_level)
    if not _is_int(code_level) or not MIN_CODE_LEVEL <= code_level <= MAX_CODE_LEVEL:
        raise ValueError("代码密度设置超出允许范围")
    if not _is_int(displayed_code_level) or not (
        MIN_CODE_LEVEL <= displayed_code_level <= MAX_CODE_LEVEL
    ):
        raise ValueError("当前批次代码密度设置无效")
    if not isinstance(payload["epub_fingerprint"], str) or not isinstance(
        payload["book_title"], str
    ):
        raise ValueError("书籍标识字段无效")
    state = ProgressState(
        format=payload["format"],
        version=payload["version"],
        template_version=payload["template_version"],
        epub_fingerprint=payload["epub_fingerprint"],
        book_title=payload["book_title"],
        confirmed_position=payload["confirmed_position"],
        displayed_start=payload["displayed_start"],
        displayed_end=payload["displayed_end"],
        chapter_index=payload["chapter_index"],
        line_budget=payload["line_budget"],
        code_level=code_level,
        displayed_code_level=displayed_code_level,
    )
    # Layout/color-only upgrades preserve confirmed and unconfirmed positions;
    # the current batch is simply rendered with the new local visual template.
    state.template_version = TEMPLATE_VERSION
    return state


class ProgressStore:
    """Read and atomically replace one EPUB's adjacent progress file."""

    def __init__(self, book: Book):
        self.book = book
        self.path = progress_path_for(book.path)
        self.writes_blocked_reason: str | None = None

    def _backup_corrupt(self) -> tuple[Path | None, str | None]:
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        candidate = self.path.with_name(f"{self.path.name}.corrupt-{timestamp}.bak")
        counter = 1
        while candidate.exists():
            candidate = self.path.with_name(
                f"{self.path.name}.corrupt-{timestamp}-{counter}.bak"
            )
            counter += 1
        try:
            os.replace(self.path, candidate)
        except OSError as exc:
            return None, str(exc)
        return candidate, None

    def load(self) -> LoadOutcome:
        fresh = ProgressState.fresh(self.book)
        if not self.path.exists():
            return LoadOutcome(fresh, False)
        try:
            with self.path.open("r", encoding="utf-8") as stream:
                payload = json.load(stream)
            # Fingerprint comparison precedes position validation. An updated
            # EPUB may have fewer units than the old file; that is a content
            # conflict, not a corrupt progress file, and must never trigger an
            # automatic reset or overwrite.
            if (
                isinstance(payload, dict)
                and payload.get("format") == STATE_FORMAT
                and payload.get("version") == STATE_VERSION
                and isinstance(payload.get("epub_fingerprint"), str)
                and payload["epub_fingerprint"] != self.book.fingerprint
            ):
                return LoadOutcome(
                    fresh,
                    True,
                    True,
                    (
                        "EPUB 内容与进度文件中的指纹不一致，已停止自动恢复。"
                        "如需从新版文件开头阅读，请连续执行两次 /novelreset。",
                    ),
                )
            state = _parse_state(payload, self.book)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError, TypeError) as exc:
            backup, backup_error = self._backup_corrupt()
            if backup is not None:
                warning = f"进度文件已损坏，旧文件已备份到：{backup}（{exc}）"
            else:
                self.writes_blocked_reason = "损坏的旧进度文件无法备份"
                warning = f"进度文件已损坏，且无法备份；本次从头开始且不会覆盖旧文件（{backup_error}）"
            return LoadOutcome(fresh, True, False, (warning,))

        return LoadOutcome(state, True)

    def save(self, state: ProgressState) -> SaveOutcome:
        if self.writes_blocked_reason is not None:
            return SaveOutcome(False, self.writes_blocked_reason)
        temporary = self.path.with_name(
            f".{self.path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
        )
        try:
            with temporary.open("x", encoding="utf-8", newline="\n") as stream:
                json.dump(asdict(state), stream, ensure_ascii=False, indent=2, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        except OSError as exc:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            return SaveOutcome(False, str(exc))
        return SaveOutcome(True)
