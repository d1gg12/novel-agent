"""Stateful local reading workflow, independent from the terminal UI."""

from __future__ import annotations

from dataclasses import dataclass

from .batching import ReadingBatch, plan_batch
from .epub import Book, load_epub
from .state import LoadOutcome, ProgressState, ProgressStore, SaveOutcome


@dataclass(slots=True)
class ReaderSession:
    book: Book
    store: ProgressStore
    state: ProgressState
    current_batch: ReadingBatch | None
    restore_blocked: bool
    load_warnings: tuple[str, ...]
    last_save: SaveOutcome | None = None

    @classmethod
    def open(cls, path: str, terminal_width: int) -> "ReaderSession":
        book = load_epub(path)
        store = ProgressStore(book)
        loaded = store.load()
        session = cls(
            book,
            store,
            loaded.state,
            None,
            loaded.fingerprint_mismatch,
            loaded.warnings,
        )
        if not session.restore_blocked:
            session._restore_or_prepare(terminal_width, loaded)
        return session

    def _restore_or_prepare(self, terminal_width: int, loaded: LoadOutcome) -> None:
        state = self.state
        if state.displayed_end > state.displayed_start:
            self.current_batch = plan_batch(
                self.book,
                state.displayed_start,
                state.line_budget,
                terminal_width,
                code_level=state.displayed_code_level,
                fixed_end=state.displayed_end,
            )
            # Rewriting the same state atomically also verifies persistence is
            # available now, so a read-only directory is reported on load.
            self.last_save = self.store.save(self.state)
            return
        if state.confirmed_position >= len(self.book.units):
            self.current_batch = None
            return
        batch = plan_batch(
            self.book,
            state.confirmed_position,
            state.line_budget,
            terminal_width,
            code_level=state.code_level,
        )
        self._set_displayed(batch)
        self.current_batch = batch
        # A current batch is persisted before display, ensuring a crash or
        # direct exit re-shows it rather than silently acknowledging it.
        self.last_save = self.store.save(self.state)

    def _set_displayed(self, batch: ReadingBatch | None) -> None:
        if batch is None:
            position = self.state.confirmed_position
            self.state.displayed_start = position
            self.state.displayed_end = position
            self.state.displayed_code_level = self.state.code_level
        else:
            self.state.displayed_start = batch.start
            self.state.displayed_end = batch.end
            self.state.chapter_index = self.book.units[batch.start].chapter_index
            self.state.displayed_code_level = self.state.code_level

    @property
    def finished(self) -> bool:
        return self.state.confirmed_position >= len(self.book.units)

    @property
    def confirmed_percent(self) -> float:
        return 100.0 * self.state.confirmed_position / len(self.book.units)

    @property
    def current_chapter_index(self) -> int:
        if self.current_batch is not None:
            return self.book.units[self.current_batch.start].chapter_index
        if self.state.confirmed_position:
            return self.book.units[min(self.state.confirmed_position - 1, len(self.book.units) - 1)].chapter_index
        return 0

    def advance(self, terminal_width: int) -> tuple[ReadingBatch | None, SaveOutcome]:
        if self.restore_blocked:
            return None, SaveOutcome(False, "EPUB 指纹不一致；请先执行两次 /novelreset")
        if self.current_batch is None:
            outcome = self.store.save(self.state)
            self.last_save = outcome
            return None, outcome

        self.state.confirmed_position = self.current_batch.end
        if self.state.confirmed_position < len(self.book.units):
            next_batch = plan_batch(
                self.book,
                self.state.confirmed_position,
                self.state.line_budget,
                terminal_width,
                code_level=self.state.code_level,
            )
            self._set_displayed(next_batch)
        else:
            next_batch = None
            self._set_displayed(None)
        # This single atomic state transition both confirms the preceding
        # batch and records the following batch as not yet confirmed.
        outcome = self.store.save(self.state)
        self.last_save = outcome
        self.current_batch = next_batch
        return next_batch, outcome

    def set_line_budget(self, value: int) -> SaveOutcome:
        if self.restore_blocked:
            return SaveOutcome(False, "EPUB 指纹不一致，未覆盖原进度")
        self.state.line_budget = value
        outcome = self.store.save(self.state)
        self.last_save = outcome
        return outcome

    def set_code_level(self, value: int) -> SaveOutcome:
        if self.restore_blocked:
            return SaveOutcome(False, "EPUB 指纹不一致，未覆盖原进度")
        self.state.code_level = value
        outcome = self.store.save(self.state)
        self.last_save = outcome
        return outcome

    def reset(self, terminal_width: int) -> tuple[ReadingBatch, SaveOutcome]:
        budget = self.state.line_budget
        code_level = self.state.code_level
        self.state = ProgressState.fresh(self.book, budget, code_level)
        self.restore_blocked = False
        batch = plan_batch(
            self.book, 0, budget, terminal_width, code_level=code_level
        )
        self._set_displayed(batch)
        self.current_batch = batch
        outcome = self.store.save(self.state)
        self.last_save = outcome
        return batch, outcome

    def save(self) -> SaveOutcome:
        if self.restore_blocked:
            return SaveOutcome(False, "EPUB 指纹不一致，未覆盖原进度")
        outcome = self.store.save(self.state)
        self.last_save = outcome
        return outcome
