"""A private, deterministic EPUB reader for the terminal."""

from .epub import Book, Chapter, ContentBlock, ReadingUnit, load_epub

__all__ = ["Book", "Chapter", "ContentBlock", "ReadingUnit", "load_epub"]
__version__ = "0.1.0"

