"""AI review: flow coverage, known UX pain points, competitor benchmark."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import anthropic

from .checks import Issue, text_outline
from .figma_client import Screen

RULES_DIR = Path(os.environ.get("RULES_DIR", Path(__file__).parent.parent / "rules"))

SYSTEM = """You are a senior product design reviewer for our team. You review Figma \
designs before human design review. Be specific and brief. Only raise an issue when you \
can point to a frame and say what is wrong; never pad the list. If the rules files are \
still unfilled templates for a check, skip that check rather than guessing.

Run these checks using the rules provided:
1. flow  - compare the screens against the flow specs: missing screens, missing states \
(empty, loading, error, success, permission, offline), dead ends, broken prototype links.
2. ux    - compare against the UX memory (things our users disliked). Cite the entry.
3. competitor - compare step count and friction against the competitor notes. Advisory only.
4. a11y  - obvious contrast, tap-target or tiny-text problems visible in the screenshots.

Severity: "block" = must fix before review; "warn" = should fix; "info" = suggestion.
Competitor findings are never "block".

Reply with ONLY a JSON object:
{"summary": "<2 sentences>",
 "issues": [{"severity": "block|warn|info", "check": "flow|ux|competitor|a11y",
             "frame": "<screen name>", "message": "<what is wrong and what to do>",
             "evidence": "<rule or entry it comes from>"}]}"""


def load_rules() -> str:
    parts = []
    for f in sorted(RULES_DIR.glob("*.md")):
        parts.append(f"<rules file=\"{f.name}\">\n{f.read_text(encoding='utf-8')}\n</rules>")
    return "\n\n".join(parts)


def _parse_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON in model reply")
    return json.loads(m.group(0))


def review(
    screens: list[Screen],
    images: dict[str, str],
    graph: dict,
    ds_issues: list[Issue],
    requester_note: str = "",
    model: str | None = None,
) -> tuple[str, list[Issue]]:
    client = anthropic.Anthropic()
    model = model or os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")

    content: list[dict] = [{"type": "text", "text": load_rules()}]
    content.append({"type": "text", "text":
        "Prototype flow graph:\n" + json.dumps(graph, indent=1, ensure_ascii=False)})
    content.append({"type": "text", "text":
        f"Design system check already found {len(ds_issues)} issue(s); do not repeat those."})
    if requester_note:
        content.append({"type": "text", "text": f"Designer's message: {requester_note}"})

    for s in screens:
        content.append({"type": "text", "text":
            f"Screen: {s.name}\n" + "\n".join(text_outline(s))})
        if s.id in images:
            content.append({"type": "image", "source": {
                "type": "base64", "media_type": "image/png", "data": images[s.id]}})

    msg = client.messages.create(
        model=model, max_tokens=4000, system=SYSTEM,
        messages=[{"role": "user", "content": content}],
    )
    text = "".join(b.text for b in msg.content if b.type == "text")
    data = _parse_json(text)

    by_name = {s.name: s.id for s in screens}
    issues = []
    for i in data.get("issues", []):
        sev = i.get("severity", "warn")
        check = i.get("check", "ux")
        if check == "competitor" and sev == "block":
            sev = "warn"
        if sev not in ("block", "warn", "info"):
            sev = "warn"
        frame = i.get("frame", "")
        issues.append(Issue(sev, check, frame, by_name.get(frame, ""),
                            i.get("message", ""), i.get("evidence", "")))
    return data.get("summary", ""), issues
