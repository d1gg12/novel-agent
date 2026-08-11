"""User-facing errors raised by novel-agent."""


class NovelAgentError(Exception):
    """Base class for expected local-reader failures."""


class EpubError(NovelAgentError):
    """The selected EPUB cannot be read by the local reader."""


class StateError(NovelAgentError):
    """The progress state is invalid or cannot be used."""

