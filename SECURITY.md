# Security Policy

## Supported versions

Security fixes are applied to the latest released minor version and the default
branch. Older versions may be asked to upgrade before receiving a fix.

| Version | Supported |
| --- | --- |
| 0.1.x | Yes |
| Earlier versions | No |

## Reporting a vulnerability

Please do not disclose a suspected vulnerability in a public issue, discussion,
or pull request.

1. Open the repository's **Security** tab.
2. Select **Report a vulnerability** to create a private security advisory.
3. Include the affected version, operating system, impact, reproduction steps,
   and the smallest safe proof of concept you can provide.

If private vulnerability reporting has not yet been enabled, open a public
issue containing only the title “Private security contact requested.” Do not
include exploit details, private book content, paths, or personal data. A
maintainer can then arrange a private channel.

The maintainers will make a best effort to acknowledge a report within five
business days, validate its impact, and coordinate disclosure after a fix is
available. Please allow reasonable remediation time before publication.

## Security and privacy boundary

`novel-agent` does not intentionally make network requests, execute subprocesses,
invoke AI models, or run the code-like text it displays. Book contents and
progress are processed locally.

EPUB files are ZIP-based documents and are parsed in the current Python process,
not in an operating-system sandbox. Open books only from sources you trust. A
security report is especially useful if a crafted EPUB can read or overwrite
unrelated files, execute code, cause unbounded resource use, corrupt progress
without warning, or cross the documented local-only boundary.
