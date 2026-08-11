# novel-agent

[简体中文](README.zh-CN.md) · English

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

A private-by-design, local-only EPUB reader that gives terminal reading the
visual rhythm of an agent session. Its activity messages, code-like blocks,
checks, and timing separators are deterministic display templates: no AI model
is contacted and no generated code is executed.

> [!NOTE]
> This is an independent community project. It is not affiliated with,
> endorsed by, or sponsored by OpenAI. “Codex” and “OpenAI” are trademarks of
> their respective owner.

## Why novel-agent?

- **Local by default** — book text, paths, and reading progress stay on your
  computer.
- **No model or network calls** — the runtime has no OpenAI SDK, HTTP client,
  telemetry, or update checker.
- **Crash-safe progress** — progress is written atomically next to each EPUB;
  an unconfirmed batch is shown again after restart.
- **Comfortable terminal UI** — colored reading passages, command completion,
  configurable batch size, and configurable code-like framing.
- **EPUB 2/3 text support** — reads DRM-free, text-based books in spine order,
  including common legacy HTML content.

## Requirements

- Python 3.11 or newer
- A terminal with Unicode and ANSI color support
- A DRM-free, text-based EPUB 2 or EPUB 3 file

Windows, macOS, and Linux are supported by the codebase and exercised by the
test suite; GitHub Actions validates Windows and Linux on supported Python
versions.

## Quick start

Clone or download this repository, open a terminal in its root, and create an
isolated environment:

```powershell
# Windows PowerShell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install .
novel-agent "C:\Books\my book.epub"
```

```bash
# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install .
novel-agent "/path/to/my book.epub"
```

The module entry point is equivalent:

```bash
python -m novel_agent "/path/to/book.epub"
```

You can also start without a path and load a book later with `/novel <path>`.
Run `novel-agent --help` for process-level options and `/novelhelp` inside the
reader for interactive commands.

## Reader commands

| Command | Description |
| --- | --- |
| `/novel <path>` | Load or switch EPUBs; quoted paths with spaces are accepted. |
| `/novelnext` | Confirm the visible batch, save progress, and show the next batch. |
| `/novelsetspeed <N>` | Target 5–100 visible source-text rows per batch. |
| `/novelsetcodelevel <N>` | Set display-only code density: `0` off through `3` dense. |
| `/novelstatus` | Show the current chapter, confirmed percentage, and state path. |
| `/novelreset` | Enter twice consecutively to reset the current book. |
| `/novelhelp` | Show local command help. |
| `/novelquit` | Save and exit; `Ctrl+C` makes the same safe-save attempt. |

Typing `/` opens command completion. Changing speed or code density takes
effect on the next batch; it does not redraw the batch already on screen.

## Progress and privacy

Progress is stored as `<book-name>.novel-agent.json` beside the EPUB. A batch
is not considered read until `/novelnext` is entered. If the EPUB contents
change, automatic restore stops instead of overwriting the old progress. A
double `/novelreset` explicitly starts over with the changed file.

At runtime, the only third-party dependencies are
[`rich`](https://github.com/Textualize/rich) and
[`prompt-toolkit`](https://github.com/prompt-toolkit/python-prompt-toolkit).
Book contents can still appear in terminal scrollback, shell history may store
the path you entered, and progress files contain the book title and a content
fingerprint. Treat those local artifacts according to your privacy needs.

EPUB files are parsed locally but not sandboxed. Only open books from sources
you trust. See [SECURITY.md](SECURITY.md) for reporting vulnerabilities.

## Supported scope

The current release focuses on text. It intentionally does not render images,
audio, CSS layout, complex tables, or footnote navigation, and it does not
circumvent DRM. See [CHANGELOG.md](CHANGELOG.md) for release notes.

## Development

```bash
python -m venv .venv
# Activate the environment using the command for your shell.
python -m pip install -e ".[test]"
python -m pytest
```

The package uses a `src/` layout:

```text
src/novel_agent/   application and EPUB reader
tests/             unit and integration-style tests
.github/           CI and contribution templates
```

Before proposing a change, read [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md).

## License

Released under the [MIT License](LICENSE).
