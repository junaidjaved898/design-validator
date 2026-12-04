"""Turn issues into a Slack message."""
from __future__ import annotations

from .checks import Issue
from .figma_client import node_url

ICON = {"block": ":red_circle:", "warn": ":large_yellow_circle:", "info": ":large_blue_circle:"}
CHECK_TITLE = {
    "ds": "Design system",
    "flow": "Flow and missing screens",
    "ux": "Known user pain points",
    "competitor": "Competitor benchmark",
    "a11y": "Accessibility",
}
ORDER = {"block": 0, "warn": 1, "info": 2}


def verdict(issues: list[Issue]) -> str:
    sev = {i.severity for i in issues}
    return "block" if "block" in sev else "warn" if "warn" in sev else "pass"


def build_blocks(file_key: str, link_url: str, n_screens: int, summary: str,
                 issues: list[Issue], skipped: list[str], max_per_check: int = 8) -> tuple[str, list[dict]]:
    v = verdict(issues)
    n_block = sum(i.severity == "block" for i in issues)
    n_warn = sum(i.severity == "warn" for i in issues)
    head = {"block": ":red_circle: Blocked", "warn": ":large_yellow_circle: Needs fixes",
            "pass": ":large_green_circle: Passed"}[v]
    title = f"{head} - {n_block} blocker(s), {n_warn} warning(s) across {n_screens} screen(s)"

    blocks: list[dict] = [
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*{title}*\n<{link_url}|Open in Figma>"}},
    ]
    if summary:
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": summary[:2900]}})

    for check, label in CHECK_TITLE.items():
        group = sorted((i for i in issues if i.check == check), key=lambda i: ORDER[i.severity])
        if not group:
            continue
        lines = []
        for i in group[:max_per_check]:
            where = f"<{node_url(file_key, i.node_id)}|{i.frame}>" if i.node_id else i.frame
            ev = f" _({i.evidence})_" if i.evidence else ""
            lines.append(f"{ICON[i.severity]} *{where}* - {i.message}{ev}")
        if len(group) > max_per_check:
            lines.append(f"_…and {len(group) - max_per_check} more_")
        blocks.append({"type": "divider"})
        blocks.append({"type": "section", "text": {
            "type": "mrkdwn", "text": (f"*{label}*\n" + "\n".join(lines))[:2900]}})

    if skipped:
        blocks.append({"type": "context", "elements": [
            {"type": "mrkdwn", "text": "Skipped: " + "; ".join(skipped)}]})
    blocks.append({"type": "context", "elements": [
        {"type": "mrkdwn", "text": "React :no_entry_sign: on this message if a finding is intentional."}]})
    return title, blocks
