"""Deterministic checks that don't need AI: design system compliance and prototype flow."""
from __future__ import annotations

from dataclasses import dataclass, asdict

from .figma_client import Screen


@dataclass
class Issue:
    severity: str   # "block" | "warn" | "info"
    check: str      # "ds" | "flow" | "ux" | "competitor" | "a11y"
    frame: str
    node_id: str
    message: str
    evidence: str = ""

    def to_dict(self):
        return asdict(self)


def _walk(node, path=()):
    yield node, path
    for child in node.get("children", []) or []:
        yield from _walk(child, path + (node.get("name", ""),))


def _rgb_hex(c):
    return "#{:02X}{:02X}{:02X}".format(*(round(c.get(k, 0) * 255) for k in "rgb"))


def ds_compliance(
    screens: list[Screen],
    library_keys: set[str],
    library_names: set[str],
    max_per_rule: int = 15,
) -> list[Issue]:
    """Flag non-library components, likely-detached components, and hardcoded styles."""
    issues: list[Issue] = []
    counts: dict[str, int] = {}

    def add(rule, issue):
        counts[rule] = counts.get(rule, 0) + 1
        if counts[rule] <= max_per_rule:
            issues.append(issue)

    for s in screens:
        for node, _ in _walk(s.document):
            t = node.get("type")
            nid, name = node.get("id", ""), node.get("name", "")

            # 1. Instances that don't come from the published library
            if t == "INSTANCE" and library_keys:
                meta = s.components.get(node.get("componentId", ""), {})
                set_meta = s.component_sets.get(meta.get("componentSetId", ""), {})
                key_ok = meta.get("key") in library_keys or set_meta.get("key") in library_keys
                if not key_ok:
                    local = not meta.get("remote", False)
                    add("non_library", Issue(
                        "block", "ds", s.name, nid,
                        f"`{name}` is a {'local' if local else 'non-library'} component, not from the design system",
                        f"component: {meta.get('name', '?')}",
                    ))

            # 2. Frames named like a library component = probably detached
            if t in ("FRAME", "GROUP") and library_names and name.strip().lower() in library_names:
                add("detached", Issue(
                    "warn", "ds", s.name, nid,
                    f"`{name}` looks like a detached copy of a library component",
                ))

            # Don't lint inside instances: their styling comes from the library
            if t == "INSTANCE":
                continue

            # 3. Hardcoded solid fills (no style, no variable)
            bound = node.get("boundVariables", {}) or {}
            styles = node.get("styles", {}) or {}
            for f in node.get("fills", []) or []:
                if f.get("type") == "SOLID" and f.get("visible", True) \
                        and "fill" not in styles and "fills" not in styles \
                        and "fills" not in bound and not (f.get("boundVariables") or {}):
                    add("hardcoded_fill", Issue(
                        "warn", "ds", s.name, nid,
                        f"`{name}` uses a hardcoded colour instead of a token",
                        _rgb_hex(f.get("color", {})),
                    ))
                    break

            # 4. Text without a text style or typography variables
            if t == "TEXT" and "text" not in styles and not any(
                    k in bound for k in ("fontSize", "fontFamily", "fontWeight", "lineHeight")):
                st = node.get("style", {})
                add("hardcoded_text", Issue(
                    "warn", "ds", s.name, nid,
                    f"Text `{name[:40]}` has no text style",
                    f"{st.get('fontFamily', '?')} {st.get('fontSize', '?')}px",
                ))

    # Summarise anything truncated so the report stays short
    for rule, n in counts.items():
        if n > max_per_rule:
            issues.append(Issue("info", "ds", "(all)", "", f"{n - max_per_rule} more `{rule}` findings not listed"))
    return issues


def prototype_graph(screens: list[Screen]) -> dict:
    """Collect prototype links between screens so the AI (and we) can spot dead ends."""
    ids = {s.id for s in screens}
    names = {s.id: s.name for s in screens}
    # map every node id to its top-level screen
    owner = {}
    for s in screens:
        for node, _ in _walk(s.document):
            owner[node.get("id")] = s.id

    edges, broken = [], []
    for s in screens:
        for node, _ in _walk(s.document):
            dests = []
            if node.get("transitionNodeID"):
                dests.append(node["transitionNodeID"])
            for inter in node.get("interactions", []) or []:
                for act in inter.get("actions", []) or []:
                    if act and act.get("destinationId"):
                        dests.append(act["destinationId"])
            for d in dests:
                target = owner.get(d, d)
                if target in ids:
                    edges.append((s.id, target, node.get("name", "")))
                else:
                    broken.append((s.id, d, node.get("name", "")))

    outgoing = {a for a, _, _ in edges}
    incoming = {t for _, t, _ in edges}
    return {
        "screens": [names[i] for i in names],
        "edges": [f"{names[a]} --[{n}]--> {names[b]}" for a, b, n in edges],
        "dead_ends": [names[i] for i in ids if i not in outgoing] if edges else [],
        "unreachable": [names[i] for i in ids if i not in incoming] if edges else [],
        "broken_links": [f"{names[a]}: `{n}` -> {d} (outside this selection)" for a, d, n in broken],
        "has_prototype": bool(edges or broken),
    }


def text_outline(screen: Screen, limit: int = 120) -> list[str]:
    """Short text inventory of a screen (component names + visible copy) for the AI."""
    lines = []
    for node, path in _walk(screen.document):
        t = node.get("type")
        if t == "INSTANCE":
            lines.append(f"[component] {node.get('name')}")
        elif t == "TEXT" and node.get("characters"):
            lines.append(f"[text] {node['characters'][:80]}")
        if len(lines) >= limit:
            lines.append("…")
            break
    return lines
