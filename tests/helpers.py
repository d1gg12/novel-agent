from __future__ import annotations

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile


def create_epub(
    path: Path,
    chapters: list[str] | None = None,
    *,
    title: str = "本地测试书",
    epub_version: int = 3,
    include_spine: bool = True,
    encrypted: bool = False,
) -> Path:
    chapters = chapters if chapters is not None else [
        "<h1>第一章</h1><p>第一句。第二句！</p>",
        "<h1>第二章</h1><blockquote><p>引用原文？</p></blockquote><p>结尾。</p>",
    ]
    container = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""
    manifest = "\n".join(
        f'<item id="chapter{index}" href="chapter{index}.xhtml" media-type="application/xhtml+xml"/>'
        for index in range(1, len(chapters) + 1)
    )
    spine = "\n".join(
        f'<itemref idref="chapter{index}"/>' for index in range(1, len(chapters) + 1)
    )
    spine_xml = f"<spine>{spine}</spine>" if include_spine else ""
    opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="{epub_version}.0"
         unique-identifier="book-id">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="book-id">local-test</dc:identifier>
    <dc:title>{title}</dc:title>
  </metadata>
  <manifest>{manifest}</manifest>
  {spine_xml}
</package>"""
    with ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip", compress_type=ZIP_STORED)
        archive.writestr("META-INF/container.xml", container, compress_type=ZIP_DEFLATED)
        archive.writestr("OEBPS/content.opf", opf, compress_type=ZIP_DEFLATED)
        for index, body in enumerate(chapters, 1):
            xhtml = f"""<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml">
  <head><title>文档 {index}</title></head>
  <body>{body}</body>
</html>"""
            archive.writestr(f"OEBPS/chapter{index}.xhtml", xhtml, compress_type=ZIP_DEFLATED)
        if encrypted:
            archive.writestr(
                "META-INF/encryption.xml",
                """<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<EncryptedData><CipherData><CipherReference URI="OEBPS/chapter1.xhtml"/></CipherData></EncryptedData>
</encryption>""",
            )
    return path

