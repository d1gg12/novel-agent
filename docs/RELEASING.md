# Publishing checklist

This repository is prepared for GitHub but intentionally contains no guessed
owner name, remote URL, credentials, or package-publishing secret. Complete the
following steps when the final GitHub location is known.

## First GitHub publication

1. Create an empty public GitHub repository; do not generate another README,
   license, or `.gitignore` on GitHub.
2. Add the final repository URLs to `pyproject.toml`:

   ```toml
   [project.urls]
   Homepage = "https://github.com/OWNER/REPOSITORY"
   Repository = "https://github.com/OWNER/REPOSITORY.git"
   Issues = "https://github.com/OWNER/REPOSITORY/issues"
   Changelog = "https://github.com/OWNER/REPOSITORY/blob/main/CHANGELOG.md"
   ```

3. Connect and push the local repository:

   ```bash
   git add .
   git commit -m "Prepare novel-agent for open source release"
   git remote add origin https://github.com/OWNER/REPOSITORY.git
   git push -u origin main
   ```

4. In GitHub settings, enable private vulnerability reporting, Dependabot
   alerts, and branch protection for `main`. Require the CI checks before merge.
5. Add a repository description and topics such as `epub`, `terminal`,
   `python`, `offline`, and `privacy`.

## Version release

1. Move relevant entries from `Unreleased` in `CHANGELOG.md` to a dated version.
2. Update the version in `pyproject.toml`, `src/novel_agent/__init__.py`, and the
   CLI `--version` string. Confirm all three agree.
3. Run the same checks as CI:

   ```bash
   python -m pip install -e ".[test]"
   python -m pytest
   python -m pip install build twine
   python -m build
   python -m twine check dist/*
   ```

4. Commit the release, create an annotated `vX.Y.Z` tag, and push both.
5. Create a GitHub Release from the tag and paste the matching changelog entry.

Publishing to PyPI is deliberately not automated. If it is added later, prefer
PyPI trusted publishing with a protected GitHub environment instead of a
long-lived API token.
