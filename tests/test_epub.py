from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

import pytest

from novel_agent.epub import load_epub, split_sentences
from novel_agent.errors import EpubError

from helpers import create_epub


def test_loads_epub3_in_spine_order_and_extracts_quotes(tmp_path: Path) -> None:
    path = create_epub(tmp_path / "中文书.epub")
    book = load_epub(path)

    assert book.title == "本地测试书"
    assert [chapter.title for chapter in book.chapters] == ["第一章", "第二章"]
    assert [chapter.source_path for chapter in book.chapters] == [
        "OEBPS/chapter1.xhtml",
        "OEBPS/chapter2.xhtml",
    ]
    assert any(unit.kind == "quote" and unit.text == "引用原文？" for unit in book.units)
    assert [unit.chapter_index for unit in book.units] == sorted(
        unit.chapter_index for unit in book.units
    )


def test_loads_epub2_namespace_and_resolves_html_entities(tmp_path: Path) -> None:
    path = create_epub(
        tmp_path / "entities.epub",
        ["<h2>标题</h2><p>A &amp; B&nbsp;C — 原文。</p><p></p>"],
        epub_version=2,
    )
    book = load_epub(path)

    visible = "".join(block.text for block in book.chapters[0].blocks)
    assert "A & B C — 原文。" in visible
    assert all(block.text for block in book.chapters[0].blocks)


def test_sentence_split_preserves_characters_and_chinese_boundaries() -> None:
    source = "甲。乙！！“丙？” 尾声…… 最后 3.14 米。"
    units = split_sentences(source)

    assert "".join(units) == source
    assert units[0] == "甲。"
    assert units[1] == "乙！！"
    assert any("“丙？” " == unit for unit in units)
    assert any("3.14" in unit for unit in units)


def test_inline_text_and_whitespace_match_browser_visible_text(tmp_path: Path) -> None:
    path = create_epub(
        tmp_path / "inline.epub",
        ["<p>保留<strong>内联</strong>文字，\n  合并源码缩进。</p>"],
    )
    book = load_epub(path)

    paragraph = next(block.text for block in book.chapters[0].blocks if block.kind == "paragraph")
    assert paragraph == "保留内联文字， 合并源码缩进。"


def test_legacy_non_xml_html_uses_standard_library_html_fallback(tmp_path: Path) -> None:
    path = create_epub(
        tmp_path / "legacy.epub",
        ["<h1>旧书</h1><p>第一行<br>第二行&nbsp;结束。<p>未闭合的新段。"],
        epub_version=2,
    )
    book = load_epub(path)

    texts = [block.text for block in book.chapters[0].blocks]
    assert texts == ["旧书", "第一行 第二行 结束。", "未闭合的新段。"]


def test_legacy_html_fallback_keeps_bare_body_text(tmp_path: Path) -> None:
    path = create_epub(
        tmp_path / "bare-legacy.epub",
        ["没有段落标签<br>但仍是正文。"],
        epub_version=2,
    )
    book = load_epub(path)

    assert len(book.chapters[0].blocks) == 1
    assert book.chapters[0].blocks[0].text == "没有段落标签 但仍是正文。"


@pytest.mark.parametrize(
    ("filename", "message"),
    [
        ("missing.epub", "找不到"),
        ("not-epub.txt", ".epub"),
    ],
)
def test_invalid_paths_have_local_errors(tmp_path: Path, filename: str, message: str) -> None:
    path = tmp_path / filename
    if path.suffix == ".txt":
        path.write_text("not an epub", encoding="utf-8")
    with pytest.raises(EpubError, match=message):
        load_epub(path)


def test_corrupt_zip_has_clear_error(tmp_path: Path) -> None:
    path = tmp_path / "broken.epub"
    path.write_bytes(b"not a zip")
    with pytest.raises(EpubError, match="损坏|有效"):
        load_epub(path)


def test_missing_spine_is_rejected(tmp_path: Path) -> None:
    path = create_epub(tmp_path / "no-spine.epub", include_spine=False)
    with pytest.raises(EpubError, match="spine"):
        load_epub(path)


def test_empty_spine_text_is_rejected(tmp_path: Path) -> None:
    path = create_epub(tmp_path / "empty.epub", [""])
    with pytest.raises(EpubError, match="没有可阅读"):
        load_epub(path)


def test_encrypted_content_is_rejected_before_extraction(tmp_path: Path) -> None:
    path = create_epub(tmp_path / "drm.epub", encrypted=True)
    with pytest.raises(EpubError, match="加密|DRM"):
        load_epub(path)


def test_missing_manifest_member_is_clear(tmp_path: Path) -> None:
    path = create_epub(tmp_path / "missing-chapter.epub")
    rewritten = tmp_path / "rewritten.epub"
    with ZipFile(path) as source, ZipFile(rewritten, "w") as target:
        for info in source.infolist():
            if info.filename != "OEBPS/chapter1.xhtml":
                target.writestr(info, source.read(info.filename))
    path.unlink()
    rewritten.rename(path)

    with pytest.raises(EpubError, match="缺少必要文件"):
        load_epub(path)
