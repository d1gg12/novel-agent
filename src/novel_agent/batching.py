"""Terminal-width-aware reading batch planning."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import re
from typing import Sequence

from prompt_toolkit.utils import get_cwidth

from .epub import Book, ReadingUnit
from .templates import TEMPLATE_VERSION, FrameTemplate, choose_template


MIN_CODE_LEVEL = 0
MAX_CODE_LEVEL = 3
DEFAULT_CODE_LEVEL = 2


@dataclass(frozen=True, slots=True)
class RenderSpan:
    """A style override for part of a logical line."""

    start: int
    end: int
    style: str


@dataclass(frozen=True, slots=True)
class RenderLine:
    """One logical line written to the ordinary terminal scrollback."""

    text: str = ""
    style: str | None = None
    spans: tuple[RenderSpan, ...] = ()


@dataclass(frozen=True, slots=True)
class ReadingBatch:
    start: int
    end: int
    template_key: str
    lines: tuple[RenderLine, ...]
    visible_lines: int
    narrative_lines: int

    @property
    def empty(self) -> bool:
        return self.start == self.end


def visible_line_count(text: str, terminal_width: int) -> int:
    """Count terminal rows used by a soft-wrapped logical line."""

    width = max(1, terminal_width)
    if not text:
        return 1
    return max(1, math.ceil(get_cwidth(text) / width))


def count_render_lines(lines: Sequence[RenderLine], terminal_width: int) -> int:
    return sum(visible_line_count(line.text, terminal_width) for line in lines)


def count_narrative_lines(lines: Sequence[RenderLine], terminal_width: int) -> int:
    """Count only source-text rows; generated framing never consumes speed."""

    return sum(
        visible_line_count(line.text, terminal_width)
        for line in lines
        if line.style is not None and line.style.startswith("novel.")
    )


def _chapter_path(book: Book, unit: ReadingUnit, template: FrameTemplate) -> str:
    number = unit.chapter_index + 1
    return f"src/chapter_{number:03d}/context.{template.extension}"


_STRING_PATTERN = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')
_COMMENT_PATTERN = re.compile(r"//.*|(?<![\w$])#.*")
_KEYWORD_PATTERN = re.compile(
    r"\b(?:fn|def|const|let|assert|return|if|else|for|in|class|mut|true|false|None)\b"
)
_FUNCTION_PATTERN = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*(?=\s*\()")
_NUMBER_PATTERN = re.compile(r"\b\d+(?:\.\d+)?\b")
_OPERATOR_PATTERN = re.compile(r"(?:->|=>|==|!=|\+=|-=|[{}()[\]:=+&])")
_VARIABLE_PATTERN = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*(?=\s*=)")
_REFERENCE_PATTERN = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*")


def _code_render_line(code_line: str, template: FrameTemplate) -> RenderLine:
    """Add inert syntax-like color spans without parsing or running code."""

    text = f"  {code_line}"
    prefix = 2
    stripped = code_line.lstrip()
    if template.key == "diff":
        if stripped.startswith("+") and not stripped.startswith("+++"):
            style = "code.added"
        elif stripped.startswith("-") and not stripped.startswith("---"):
            style = "code.removed"
        elif stripped.startswith("@@"):
            style = "code.meta"
        else:
            style = "code.comment"
        return RenderLine(text, "agent.code", (RenderSpan(prefix, len(text), style),))

    spans: list[RenderSpan] = []
    protected: list[tuple[int, int]] = []

    def add_matches(
        pattern: re.Pattern[str],
        style: str,
        *,
        protect: bool = False,
        allow_protected: bool = False,
    ) -> None:
        for match in pattern.finditer(code_line):
            start, end = match.span()
            if not allow_protected and any(
                start < protected_end and end > protected_start
                for protected_start, protected_end in protected
            ):
                continue
            spans.append(RenderSpan(start + prefix, end + prefix, style))
            if protect:
                protected.append((start, end))

    add_matches(_STRING_PATTERN, "code.string", protect=True)
    add_matches(_COMMENT_PATTERN, "code.comment", protect=True)
    add_matches(_KEYWORD_PATTERN, "code.keyword")
    add_matches(_FUNCTION_PATTERN, "code.function")
    add_matches(_NUMBER_PATTERN, "code.number")
    add_matches(_VARIABLE_PATTERN, "code.variable")
    add_matches(_OPERATOR_PATTERN, "code.operator")
    # Shell-style interpolations keep their own color even inside a quoted
    # string, matching the layered coloring used by Codex command output.
    add_matches(_REFERENCE_PATTERN, "code.reference", allow_protected=True)
    return RenderLine(text, "agent.code", tuple(spans))


def _section_ranges(start: int, end: int) -> tuple[tuple[int, int], ...]:
    """Distribute a batch across up to four separate narrative sections."""

    unit_count = end - start
    section_count = min(4, unit_count)
    base_size, larger_sections = divmod(unit_count, section_count)
    ranges: list[tuple[int, int]] = []
    cursor = start
    for index in range(section_count):
        size = base_size + (1 if index < larger_sections else 0)
        ranges.append((cursor, cursor + size))
        cursor += size
    return tuple(ranges)


_CONTINUATION_DETAILS = (
    "Narrative buffer aligned; continuing locally...",
    "Scene boundary checked; preserving original text...",
    "Character context synchronized; opening the next passage...",
)

_CONTINUATION_ACTIONS = (
    "Checked scene continuity",
    "Reviewed character state",
    "Inspected narrative handoff",
)


def _append_novel_units(lines: list[RenderLine], units: Sequence[ReadingUnit]) -> None:
    for unit in units:
        if unit.kind == "heading":
            lines.append(RenderLine(f"  # {unit.text}", "novel.heading"))
        elif unit.kind == "quote":
            lines.append(RenderLine(f"  │ {unit.text}", "novel.quote"))
        else:
            lines.append(RenderLine(f"  {unit.text}", "novel.text"))


def _code_section_indexes(section_count: int, code_level: int) -> frozenset[int]:
    """Choose code insertion points as narrative sections accumulate."""

    if code_level <= MIN_CODE_LEVEL:
        return frozenset()
    interval = {1: 3, 2: 2, 3: 1}[min(code_level, MAX_CODE_LEVEL)]
    return frozenset(range(0, section_count, interval))


def _append_code_block(lines: list[RenderLine], template: FrameTemplate) -> None:
    lines.extend(_code_render_line(code_line, template) for code_line in template.code)
    lines.append(RenderLine())


def _worked_line(book: Book, start: int, end: int, terminal_width: int) -> RenderLine:
    """Create a stable Codex-style local activity-duration separator."""

    seed = f"worked:{TEMPLATE_VERSION}:{book.fingerprint}:{start}:{end}".encode("ascii")
    seconds = 18 + int.from_bytes(hashlib.sha256(seed).digest()[:2], "big") % 360
    if seconds >= 60:
        duration = f"{seconds // 60}m {seconds % 60}s"
    else:
        duration = f"{seconds}s"
    label = f" Worked for {duration} "
    right_rule = max(3, max(20, terminal_width) - 1 - get_cwidth(label))
    return RenderLine(f"─{label}{'─' * right_rule}", "agent.worked")


def compose_lines(
    book: Book,
    start: int,
    end: int,
    template: FrameTemplate | None = None,
    terminal_width: int = 80,
    code_level: int = DEFAULT_CODE_LEVEL,
) -> tuple[RenderLine, ...]:
    """Create inert, code-like framing and the unmodified source units."""

    if start < 0 or end <= start or end > len(book.units):
        raise ValueError("a rendered batch must contain at least one valid reading unit")
    chosen = template or choose_template(book.fingerprint, start)
    first = book.units[start]
    chapter_path = _chapter_path(book, first, chosen)
    path_prefix = "  └ Read "
    path_line = f"{path_prefix}{chapter_path}"
    lines: list[RenderLine] = [
        RenderLine(f"• {chosen.inspection}", "agent.action"),
        RenderLine(
            path_line,
            "agent.detail",
            (RenderSpan(len(path_prefix), len(path_line), "agent.path"),),
        ),
        RenderLine(),
        RenderLine("• Working", "agent.action"),
        RenderLine(f"  {chosen.activity}", "agent.detail"),
        RenderLine(),
    ]
    sections = _section_ranges(start, end)
    code_indexes = _code_section_indexes(len(sections), code_level)
    for section_index, (section_start, section_end) in enumerate(sections):
        if section_index in code_indexes:
            code_template = (
                chosen
                if section_index == 0
                else choose_template(book.fingerprint, section_start)
            )
            _append_code_block(lines, code_template)
        _append_novel_units(lines, book.units[section_start:section_end])
        if section_index + 1 < len(sections):
            detail = _CONTINUATION_DETAILS[section_index % len(_CONTINUATION_DETAILS)]
            action = _CONTINUATION_ACTIONS[section_index % len(_CONTINUATION_ACTIONS)]
            lines.extend(
                (
                    RenderLine(),
                    RenderLine(f"• {action}", "agent.action"),
                    RenderLine(f"  └ {detail}", "agent.detail"),
                    RenderLine(),
                )
            )
    lines.extend(
        (
            RenderLine(),
            RenderLine(f"✓ {chosen.result}", "agent.success"),
            RenderLine(),
            _worked_line(book, start, end, terminal_width),
        )
    )
    return tuple(lines)


def plan_batch(
    book: Book,
    start: int,
    line_budget: int,
    terminal_width: int,
    *,
    code_level: int = DEFAULT_CODE_LEVEL,
    fixed_end: int | None = None,
) -> ReadingBatch:
    """Plan a batch whose speed budget counts source text and nothing else.

    ``fixed_end`` re-creates an already displayed, unconfirmed batch after a
    restart; it intentionally ignores a newly resized terminal.
    """

    if not 0 <= start <= len(book.units):
        raise ValueError("batch start is outside the book")
    if start == len(book.units):
        return ReadingBatch(start, start, "", (), 0, 0)
    if fixed_end is not None:
        if not start < fixed_end <= len(book.units):
            raise ValueError("saved batch end is outside the book")
        template = choose_template(book.fingerprint, start)
        lines = compose_lines(
            book, start, fixed_end, template, terminal_width, code_level
        )
        return ReadingBatch(
            start,
            fixed_end,
            template.key,
            lines,
            count_render_lines(lines, terminal_width),
            count_narrative_lines(lines, terminal_width),
        )

    budget = max(1, line_budget)
    template = choose_template(book.fingerprint, start)
    end = start + 1  # A batch always contains at least one complete source unit.
    selected_lines = compose_lines(
        book, start, end, template, terminal_width, code_level
    )
    selected_narrative_count = count_narrative_lines(selected_lines, terminal_width)
    while end < len(book.units):
        candidate = compose_lines(
            book, start, end + 1, template, terminal_width, code_level
        )
        candidate_narrative_count = count_narrative_lines(candidate, terminal_width)
        if candidate_narrative_count > budget:
            break
        end += 1
        selected_lines = candidate
        selected_narrative_count = candidate_narrative_count
    return ReadingBatch(
        start,
        end,
        template.key,
        selected_lines,
        count_render_lines(selected_lines, terminal_width),
        selected_narrative_count,
    )
