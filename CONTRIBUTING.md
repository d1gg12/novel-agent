# Contributing to novel-agent

Thank you for helping improve `novel-agent`. Small bug fixes, EPUB compatibility
improvements, documentation, accessibility work, and focused feature proposals
are all welcome.

By participating, you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Before you start

- Search existing issues before opening a new one.
- Use an issue to discuss broad UI changes, new dependencies, state-file format
  changes, or features that expand the privacy boundary.
- Never attach copyrighted books, personal reading-state files, credentials, or
  private terminal output to an issue. Create the smallest synthetic EPUB that
  reproduces a parsing problem.
- Report vulnerabilities privately by following [SECURITY.md](SECURITY.md).

## Development setup

Python 3.11 or newer is required.

```bash
python -m venv .venv
# Activate .venv using the command for your shell.
python -m pip install --upgrade pip
python -m pip install -e ".[test]"
python -m pytest
```

The test suite creates its EPUB fixtures at runtime and does not require a real
book. Run the command-line smoke checks when changing packaging or entry points:

```bash
novel-agent --version
python -m novel_agent --version
```

## Project conventions

- Keep Python compatible with every version declared in `pyproject.toml`.
- Prefer the standard library unless a dependency has a clear user benefit and
  its privacy, maintenance, and package-size costs have been discussed.
- Preserve the local-only boundary. Network access, telemetry, subprocess
  execution, model calls, and execution of display-only code are out of scope
  unless the project explicitly changes direction in a public design discussion.
- Keep user-facing errors actionable. The interactive UI currently uses
  Simplified Chinese; documentation changes should keep the English and Chinese
  README files aligned where practical.
- Add or update tests for behavior changes. EPUB parser fixes should use a tiny
  generated fixture in `tests/helpers.py` or the relevant test module.
- Do not commit EPUB books, progress JSON, virtual environments, build output,
  caches, or secrets.

## Pull requests

Keep each pull request focused. In its description, explain the user-visible
problem, the chosen behavior, the tests run, and any privacy or state migration
impact. Link the relevant issue when one exists.

Maintainers may ask for a change to be split when review or rollback would be
safer that way. Passing CI is required but does not replace review.

## Commit messages

Use short, imperative subjects that explain the outcome, for example:

```text
Handle empty EPUB spine entries
Document progress recovery behavior
```

There is no required commit-message framework.
