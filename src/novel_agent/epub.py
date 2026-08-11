"""Small, dependency-free EPUB 2/3 text extractor.

The implementation deliberately uses only ``zipfile`` and the standard XML
stack. EPUB content never leaves the process.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
import posixpath
import re
from typing import Iterable
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile

from .errors import EpubError


@dataclass(frozen=True, slots=True)
class ContentBlock:
    """A visible block extracted from an XHTML spine document."""

    kind: str
    text: str


@dataclass(frozen=True, slots=True)
class Chapter:
    """One readable document in EPUB spine order."""

    title: str
    source_path: str
    blocks: tuple[ContentBlock, ...]


@dataclass(frozen=True, slots=True)
class ReadingUnit:
    """The smallest piece that a reading batch may keep or defer as a whole."""

    chapter_index: int
    kind: str
    text: str


@dataclass(frozen=True, slots=True)
class Book:
    """A parsed, local EPUB in reading order."""

    path: Path
    title: str
    fingerprint: str
    chapters: tuple[Chapter, ...]
    units: tuple[ReadingUnit, ...]


_BLOCK_TAGS = {"p", "li", "pre", "h1", "h2", "h3", "h4", "h5", "h6"}
_HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_EXCLUDED_TAGS = {"script", "style", "svg", "math", "noscript"}
_CLOSING_PUNCTUATION = set('"\'”’」』）》】）〕〉》')
_SENTENCE_END = set("。！？!?…")


def _local_name(name: str) -> str:
    return name.rsplit("}", 1)[-1].lower()


def _first_descendant(root: ET.Element, local_name: str) -> ET.Element | None:
    wanted = local_name.lower()
    return next((node for node in root.iter() if _local_name(node.tag) == wanted), None)


def _children(root: ET.Element, local_name: str) -> Iterable[ET.Element]:
    wanted = local_name.lower()
    return (node for node in root.iter() if _local_name(node.tag) == wanted)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _visible_text(element: ET.Element) -> str:
    pieces: list[str] = []

    def visit(node: ET.Element) -> None:
        if _local_name(node.tag) in _EXCLUDED_TAGS:
            return
        if node.text:
            pieces.append(node.text)
        for child in node:
            visit(child)
            if child.tail:
                pieces.append(child.tail)

    visit(element)
    # HTML collapses ordinary source whitespace. Doing the same removes XML
    # indentation without changing the text a reader would see in a browser.
    return re.sub(r"\s+", " ", "".join(pieces)).strip()


def _decode_xhtml(data: bytes) -> str:
    declaration = data[:256].decode("ascii", errors="ignore")
    match = re.search(r"encoding\s*=\s*['\"]([^'\"]+)", declaration, re.I)
    encodings = [match.group(1)] if match else []
    encodings.extend(["utf-8-sig", "utf-16"])
    for encoding in encodings:
        try:
            return data.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    raise EpubError("章节文本编码无效，无法在本地解码。")


class _LocalHTMLExtractor(HTMLParser):
    """Fallback for legacy EPUB 2 documents which are HTML, not strict XML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[ContentBlock] = []
        self.document_title: str | None = None
        self._title_parts: list[str] | None = None
        self._active_tag: str | None = None
        self._active_kind: str | None = None
        self._active_parts: list[str] = []
        self._quote_depth = 0
        self._loose_quote: list[str] = []
        self._body_depth = 0
        self._head_depth = 0
        self._loose_body: list[str] = []
        self._excluded_depth = 0

    @staticmethod
    def _clean(parts: list[str]) -> str:
        return re.sub(r"\s+", " ", "".join(parts)).strip()

    def _finish_active(self) -> None:
        if self._active_tag is None or self._active_kind is None:
            return
        text = self._clean(self._active_parts)
        if text:
            self.blocks.append(ContentBlock(self._active_kind, text))
        self._active_tag = None
        self._active_kind = None
        self._active_parts = []

    def _flush_loose_quote(self) -> None:
        text = self._clean(self._loose_quote)
        if text:
            self.blocks.append(ContentBlock("quote", text))
        self._loose_quote = []

    def _flush_loose_body(self) -> None:
        text = self._clean(self._loose_body)
        if text:
            self.blocks.append(ContentBlock("paragraph", text))
        self._loose_body = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in _EXCLUDED_TAGS:
            self._excluded_depth += 1
            return
        if self._excluded_depth:
            return
        if tag == "head":
            self._head_depth += 1
            return
        if tag == "body":
            self._body_depth += 1
            return
        if tag == "title":
            self._title_parts = []
            return
        if tag == "blockquote":
            self._quote_depth += 1
            return
        if tag in _BLOCK_TAGS:
            # Malformed HTML sometimes starts a new paragraph without closing
            # the preceding one. Treat the new block as an implicit close.
            self._finish_active()
            if self._quote_depth:
                self._flush_loose_quote()
            else:
                self._flush_loose_body()
            self._active_tag = tag
            self._active_kind = (
                "heading" if tag in _HEADING_TAGS else ("quote" if self._quote_depth else "paragraph")
            )
            self._active_parts = []
        elif tag == "br":
            if self._active_tag is not None:
                self._active_parts.append("\n")
            elif self._quote_depth:
                self._loose_quote.append("\n")
            elif self._body_depth:
                self._loose_body.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in _EXCLUDED_TAGS:
            if self._excluded_depth:
                self._excluded_depth -= 1
            return
        if self._excluded_depth:
            return
        if tag == "head" and self._head_depth:
            self._head_depth -= 1
            return
        if tag == "body" and self._body_depth:
            self._finish_active()
            self._flush_loose_quote()
            self._flush_loose_body()
            self._body_depth -= 1
            return
        if tag == "title" and self._title_parts is not None:
            title = self._clean(self._title_parts)
            self.document_title = title or self.document_title
            self._title_parts = None
            return
        if tag == self._active_tag:
            self._finish_active()
        if tag == "blockquote" and self._quote_depth:
            self._finish_active()
            self._flush_loose_quote()
            self._quote_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._excluded_depth:
            return
        if self._title_parts is not None:
            self._title_parts.append(data)
        elif self._active_tag is not None:
            self._active_parts.append(data)
        elif self._quote_depth:
            self._loose_quote.append(data)
        elif self._body_depth and not self._head_depth:
            self._loose_body.append(data)

    def close(self) -> None:
        super().close()
        self._finish_active()
        self._flush_loose_quote()
        self._flush_loose_body()


def _extract_xhtml(data: bytes, source_path: str) -> tuple[str | None, list[ContentBlock]]:
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        # Some EPUB 2 books contain HTML entities such as &nbsp; which are
        # valid in HTML but not predefined by XML. Resolve common entities and
        # retry without using a permissive external parser.
        text = _decode_xhtml(data)
        replacements = {
            "&nbsp;": "&#160;",
            "&copy;": "&#169;",
            "&reg;": "&#174;",
            "&hellip;": "&#8230;",
            "&mdash;": "&#8212;",
            "&ndash;": "&#8211;",
            "&ldquo;": "&#8220;",
            "&rdquo;": "&#8221;",
            "&lsquo;": "&#8216;",
            "&rsquo;": "&#8217;",
        }
        for entity, numeric in replacements.items():
            text = text.replace(entity, numeric)
        try:
            root = ET.fromstring(text)
        except ET.ParseError:
            parser = _LocalHTMLExtractor()
            try:
                parser.feed(_decode_xhtml(data))
                parser.close()
            except (UnicodeError, ValueError) as exc:
                raise EpubError(f"章节 HTML 无效：{source_path}（{exc}）") from exc
            if not parser.blocks:
                raise EpubError(f"章节 XHTML/HTML 无有效正文：{source_path}")
            return parser.document_title, parser.blocks

    document_title = None
    title_node = _first_descendant(root, "title")
    if title_node is not None:
        document_title = _visible_text(title_node) or None

    body_node = _first_descendant(root, "body")
    body = body_node if body_node is not None else root
    blocks: list[ContentBlock] = []

    def walk(node: ET.Element, in_quote: bool = False) -> None:
        tag = _local_name(node.tag)
        if tag in _EXCLUDED_TAGS:
            return
        if tag == "blockquote":
            selectable = any(
                _local_name(desc.tag) in _BLOCK_TAGS for desc in node.iter() if desc is not node
            )
            if selectable:
                for child in node:
                    walk(child, True)
            else:
                text = _visible_text(node)
                if text:
                    blocks.append(ContentBlock("quote", text))
            return
        if tag in _BLOCK_TAGS:
            text = _visible_text(node)
            if text:
                kind = "heading" if tag in _HEADING_TAGS else ("quote" if in_quote else "paragraph")
                blocks.append(ContentBlock(kind, text))
            return
        for child in node:
            walk(child, in_quote)

    walk(body)
    if not blocks:
        fallback = _visible_text(body)
        if fallback:
            blocks.append(ContentBlock("paragraph", fallback))
    return document_title, blocks


def split_sentences(text: str) -> tuple[str, ...]:
    """Split at natural sentence boundaries while preserving every character.

    Whitespace following a boundary stays attached to the preceding unit, so
    concatenating the return value recreates ``text`` exactly.
    """

    if not text:
        return ()
    units: list[str] = []
    start = 0
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        boundary = char in _SENTENCE_END
        if char == ".":
            previous_digit = index > 0 and text[index - 1].isdigit()
            next_digit = index + 1 < length and text[index + 1].isdigit()
            boundary = not (previous_digit and next_digit)
        if not boundary:
            index += 1
            continue

        end = index + 1
        # Keep ellipses, repeated exclamation marks, and closing quotation
        # marks with the sentence they terminate.
        while end < length and (text[end] == char or text[end] in _CLOSING_PUNCTUATION):
            end += 1
        # A Latin full stop is a boundary only when it really ends a token.
        if char == "." and end < length and not text[end].isspace():
            index += 1
            continue
        while end < length and text[end].isspace():
            end += 1
        units.append(text[start:end])
        start = end
        index = end
    if start < length:
        units.append(text[start:])
    return tuple(unit for unit in units if unit)


def _safe_member_path(opf_path: str, href: str) -> str:
    parsed = urlsplit(href)
    decoded = unquote(parsed.path).replace("\\", "/")
    if not decoded:
        raise EpubError("OPF manifest 包含空的章节路径。")
    joined = posixpath.normpath(posixpath.join(posixpath.dirname(opf_path), decoded))
    if joined == ".." or joined.startswith("../") or PurePosixPath(joined).is_absolute():
        raise EpubError(f"EPUB 包含越界路径，已拒绝读取：{href}")
    return joined


def _member_lookup(archive: ZipFile, wanted: str) -> str:
    names = archive.namelist()
    if wanted in names:
        return wanted
    matches = [name for name in names if name.lower() == wanted.lower()]
    if len(matches) == 1:
        return matches[0]
    raise EpubError(f"EPUB 缺少必要文件：{wanted}")


def _read_xml(archive: ZipFile, member: str, label: str) -> ET.Element:
    actual = _member_lookup(archive, member)
    try:
        return ET.fromstring(archive.read(actual))
    except ET.ParseError as exc:
        raise EpubError(f"{label} XML 无效：{exc}") from exc


def load_epub(path: str | Path) -> Book:
    """Load a DRM-free text EPUB without network or subprocess access."""

    book_path = Path(path).expanduser().resolve()
    if not book_path.exists():
        raise EpubError(f"找不到 EPUB：{book_path}")
    if not book_path.is_file():
        raise EpubError(f"路径不是文件：{book_path}")
    if book_path.suffix.lower() != ".epub":
        raise EpubError("请选择扩展名为 .epub 的文件。")

    try:
        fingerprint = _sha256(book_path)
        with ZipFile(book_path) as archive:
            lower_names = {name.lower(): name for name in archive.namelist()}
            encryption_name = lower_names.get("meta-inf/encryption.xml")
            if encryption_name:
                try:
                    encryption = ET.fromstring(archive.read(encryption_name))
                except ET.ParseError as exc:
                    raise EpubError("EPUB 加密清单无效，无法确认正文可读性。") from exc
                if any(_local_name(node.tag) == "encrypteddata" for node in encryption.iter()):
                    raise EpubError("检测到加密或 DRM 内容；仅支持无 DRM 的文本 EPUB。")

            container = _read_xml(archive, "META-INF/container.xml", "container.xml")
            rootfiles = list(_children(container, "rootfile"))
            if not rootfiles:
                raise EpubError("container.xml 未声明 OPF 包文件。")
            preferred = next(
                (
                    node
                    for node in rootfiles
                    if node.attrib.get("media-type") == "application/oebps-package+xml"
                ),
                rootfiles[0],
            )
            opf_path = preferred.attrib.get("full-path", "").replace("\\", "/")
            if not opf_path:
                raise EpubError("container.xml 中的 OPF 路径为空。")
            opf = _read_xml(archive, opf_path, "OPF")

            metadata = _first_descendant(opf, "metadata")
            title = None
            if metadata is not None:
                title_node = _first_descendant(metadata, "title")
                if title_node is not None:
                    title = _visible_text(title_node) or None
            title = title or book_path.stem

            manifest_node = _first_descendant(opf, "manifest")
            spine_node = _first_descendant(opf, "spine")
            if manifest_node is None:
                raise EpubError("OPF 缺少 manifest。")
            if spine_node is None:
                raise EpubError("OPF 缺少 spine，无法确定阅读顺序。")

            manifest: dict[str, tuple[str, str]] = {}
            for item in manifest_node:
                if _local_name(item.tag) != "item":
                    continue
                item_id = item.attrib.get("id")
                href = item.attrib.get("href")
                if item_id and href:
                    manifest[item_id] = (href, item.attrib.get("media-type", ""))

            spine_ids = [
                item.attrib.get("idref", "")
                for item in spine_node
                if _local_name(item.tag) == "itemref" and item.attrib.get("linear", "yes") != "no"
            ]
            if not spine_ids:
                raise EpubError("OPF spine 为空，无法确定阅读顺序。")

            chapters: list[Chapter] = []
            for idref in spine_ids:
                entry = manifest.get(idref)
                if entry is None:
                    raise EpubError(f"spine 引用了 manifest 中不存在的项目：{idref}")
                href, media_type = entry
                if media_type and media_type not in {"application/xhtml+xml", "text/html"}:
                    continue
                member = _safe_member_path(opf_path, href)
                actual_member = _member_lookup(archive, member)
                document_title, blocks = _extract_xhtml(archive.read(actual_member), member)
                if not blocks:
                    continue
                heading = next((block.text for block in blocks if block.kind == "heading"), None)
                chapter_title = heading or document_title or Path(unquote(href)).stem
                chapters.append(Chapter(chapter_title, member, tuple(blocks)))
    except BadZipFile as exc:
        raise EpubError("文件不是有效的 EPUB/ZIP，或文件已经损坏。") from exc
    except RuntimeError as exc:
        raise EpubError(f"EPUB 内容无法解压，文件可能使用了 ZIP 加密：{exc}") from exc
    except OSError as exc:
        raise EpubError(f"无法读取 EPUB：{exc}") from exc

    units: list[ReadingUnit] = []
    for chapter_index, chapter in enumerate(chapters):
        for block in chapter.blocks:
            parts = (block.text,) if block.kind == "heading" else split_sentences(block.text)
            units.extend(ReadingUnit(chapter_index, block.kind, part) for part in parts)
    if not units:
        raise EpubError("EPUB 的 spine 中没有可阅读的文本内容。")
    return Book(book_path, title, fingerprint, tuple(chapters), tuple(units))
