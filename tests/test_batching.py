from __future__ import annotations

from pathlib import Path

from novel_agent.batching import (
    compose_lines,
    plan_batch,
    visible_line_count,
)
from novel_agent.epub import Book, Chapter, ContentBlock, ReadingUnit
from novel_agent.templates import TEMPLATES, choose_template


def make_book(texts: list[str]) -> Book:
    blocks = tuple(ContentBlock("paragraph", text) for text in texts)
    chapter = Chapter("Chapter", "OPS/chapter.xhtml", blocks)
    units = tuple(ReadingUnit(0, "paragraph", text) for text in texts)
    return Book(Path("book.epub"), "Book", "ab" * 32, (chapter,), units)


def test_chinese_wide_characters_count_as_two_cells() -> None:
    assert visible_line_count("中文", 4) == 1
    assert visible_line_count("中文一", 4) == 2
    assert visible_line_count("abcd", 4) == 1
    assert visible_line_count("abcde", 4) == 2


def test_batch_is_deterministic_for_book_and_position() -> None:
    book = make_book([f"句子 {index}。" for index in range(20)])
    first = plan_batch(book, 0, 30, 80)
    second = plan_batch(book, 0, 30, 80)

    assert first == second
    assert choose_template(book.fingerprint, 0) == choose_template(book.fingerprint, 0)
    assert first.template_key in {template.key for template in TEMPLATES}


def test_budget_keeps_complete_units_and_at_least_one() -> None:
    book = make_book(["短句。", "下一句。", "再下一句。"])
    tiny = plan_batch(book, 0, 1, 40)

    assert tiny.end == 1
    assert tiny.visible_lines > 1
    rendered = "\n".join(line.text for line in tiny.lines)
    assert "短句。" in rendered
    assert "下一句。" not in rendered


def test_long_source_unit_may_exceed_budget_without_being_split() -> None:
    source = "长" * 200
    book = make_book([source, "第二单元"])
    batch = plan_batch(book, 0, 5, 20)

    assert batch.end == 1
    assert batch.visible_lines > 5
    assert source in "\n".join(line.text for line in batch.lines)


def test_fixed_end_recreates_same_unconfirmed_content_after_resize() -> None:
    book = make_book([f"unit-{index}" for index in range(20)])
    original = plan_batch(book, 0, 30, 80)
    resized = plan_batch(book, 0, 30, 25, fixed_end=original.end)

    assert resized.start == original.start
    assert resized.end == original.end
    original_content = [line.text for line in original.lines if line.style != "agent.worked"]
    resized_content = [line.text for line in resized.lines if line.style != "agent.worked"]
    assert resized_content == original_content
    assert resized.visible_lines >= original.visible_lines


def test_template_code_block_is_always_complete() -> None:
    book = make_book(["正文。"])
    template = choose_template(book.fingerprint, 0)
    lines = compose_lines(book, 0, 1, template)
    rendered = [line.text for line in lines]

    for code_line in template.code:
        assert f"  {code_line}" in rendered


def test_one_batch_can_scatter_text_across_multiple_passages() -> None:
    book = make_book([f"正文部分 {index}。" for index in range(6)])
    lines = compose_lines(book, 0, 6)
    rendered = [line.text for line in lines]

    passage_markers = [
        line
        for line in rendered
        if line
        in {
            "• Checked scene continuity",
            "• Reviewed character state",
            "• Inspected narrative handoff",
        }
    ]
    assert passage_markers == [
        "• Checked scene continuity",
        "• Reviewed character state",
        "• Inspected narrative handoff",
    ]
    novel_lines = [line.text for line in lines if line.style == "novel.text"]
    assert novel_lines == [f"  正文部分 {index}。" for index in range(6)]


def test_code_lines_have_multiple_syntax_color_roles() -> None:
    book = make_book(["正文。"])
    colored_roles: set[str] = set()
    for template in TEMPLATES:
        lines = compose_lines(book, 0, 1, template)
        for line in lines:
            colored_roles.update(span.style for span in line.spans)

    assert {"code.keyword", "code.function", "code.string"} <= colored_roles
    assert {"code.added", "code.removed", "code.meta"} <= colored_roles
    assert {"code.variable", "code.reference"} <= colored_roles


def test_generated_read_path_has_inline_color() -> None:
    book = make_book(["正文。"])
    path_line = next(line for line in compose_lines(book, 0, 1) if "└ Read " in line.text)

    assert len(path_line.spans) == 1
    assert path_line.spans[0].style == "agent.path"
    assert path_line.text[path_line.spans[0].start : path_line.spans[0].end].startswith(
        "src/chapter_"
    )


def test_worked_separator_is_deterministic_and_fills_terminal_width() -> None:
    book = make_book(["正文。", "下一句。"])
    first = compose_lines(book, 0, 2, terminal_width=64)
    second = compose_lines(book, 0, 2, terminal_width=64)
    worked = [line for line in first if line.style == "agent.worked"]

    assert len(worked) == 1
    assert worked[0].text.startswith("─ Worked for ")
    assert worked[0].text == next(line.text for line in second if line.style == "agent.worked")
    assert visible_line_count(worked[0].text, 64) == 1


def test_speed_budget_counts_only_narrative_rows_at_every_code_level() -> None:
    book = make_book([f"正文 {index}。" for index in range(20)])
    batches = [
        plan_batch(book, 0, 5, 80, code_level=level) for level in range(4)
    ]

    assert {batch.end for batch in batches} == {5}
    assert {batch.narrative_lines for batch in batches} == {5}
    assert batches[3].visible_lines > batches[0].visible_lines


def test_code_blocks_fill_in_as_passages_grow_and_follow_density() -> None:
    book = make_book([f"正文 {index}。" for index in range(4)])

    def block_count(unit_count: int, level: int) -> int:
        lines = compose_lines(book, 0, unit_count, code_level=level)
        count = 0
        previous_was_code = False
        for line in lines:
            is_code = line.style == "agent.code"
            if is_code and not previous_was_code:
                count += 1
            previous_was_code = is_code
        return count

    assert [block_count(3, level) for level in range(4)] == [0, 1, 2, 3]
    assert block_count(1, 2) == 1
    assert block_count(3, 2) == 2
