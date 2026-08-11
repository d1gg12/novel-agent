"""Deterministic visual framing for reading batches.

These strings are display-only. Nothing in this module invokes, compiles, or
interprets the code-like content.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib


TEMPLATE_VERSION = 5


@dataclass(frozen=True, slots=True)
class FrameTemplate:
    key: str
    extension: str
    inspection: str
    activity: str
    code: tuple[str, ...]
    result: str


TEMPLATES: tuple[FrameTemplate, ...] = (
    FrameTemplate(
        "rust",
        "rs",
        "Inspecting narrative state",
        "Updating scene continuity and character state...",
        (
            "fn reconcile_context(state: &mut SceneState) {",
            "    state.advance();",
            "}",
        ),
        "Tests passed: narrative continuity preserved",
    ),
    FrameTemplate(
        "python",
        "py",
        "Reviewing chapter context",
        "Resolving the next readable transition...",
        (
            "def advance_scene(context: SceneContext) -> None:",
            "    context.preserve_voice()",
            "    context.advance()",
        ),
        "Tests passed: voice and pacing remain stable",
    ),
    FrameTemplate(
        "typescript",
        "ts",
        "Tracing character state",
        "Applying the next local context window...",
        (
            "const nextScene = timeline.advance({",
            "  preserveContinuity: true,",
            "  mode: \"local-only\",",
            "});",
        ),
        "Checks passed: character state is consistent",
    ),
    FrameTemplate(
        "shell",
        "sh",
        "Scanning narrative workspace",
        "Preparing a deterministic reading window...",
        (
            "scene_state=\"ready\"",
            "chapter_mode=\"preserve-original\"",
            "printf '%s\\n' \"$scene_state\"",
        ),
        "Local checks passed: source text unchanged",
    ),
    FrameTemplate(
        "diff",
        "diff",
        "Comparing scene transitions",
        "Reconciling the current and next narrative states...",
        (
            "--- a/narrative/context",
            "+++ b/narrative/context",
            "@@ continuity @@",
            "-status: waiting",
            "+status: advancing",
        ),
        "Diff validated: transition applies cleanly",
    ),
    FrameTemplate(
        "tests",
        "test.py",
        "Running local context checks",
        "Verifying the next passage boundary...",
        (
            "def test_scene_boundary():",
            "    assert passage.is_complete",
            "    assert passage.original_text == source.text",
        ),
        "2 tests passed: boundary and source fidelity",
    ),
)


def choose_template(fingerprint: str, position: int) -> FrameTemplate:
    """Select the same template for the same book and content position."""

    seed = f"{TEMPLATE_VERSION}:{fingerprint}:{position}".encode("ascii")
    value = int.from_bytes(hashlib.sha256(seed).digest()[:8], "big")
    return TEMPLATES[value % len(TEMPLATES)]
