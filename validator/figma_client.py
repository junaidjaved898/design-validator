"""Thin Figma REST API client: parse links, fetch screens, render images."""
from __future__ import annotations

import base64
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlparse

import requests

API = "https://api.figma.com/v1"

# Slack wraps links as <https://...|label> or <https://...>
FIGMA_URL_RE = re.compile(
    r"https://(?:www\.)?figma\.com/(?:design|file|proto|board)/[A-Za-z0-9]+[^\s|>]*"
)


@dataclass
class FigmaLink:
    url: str
    file_key: str
    node_id: str | None  # API form, e.g. "12:345"


def find_figma_links(text: str) -> list[FigmaLink]:
    links = []
    for m in FIGMA_URL_RE.finditer(text or ""):
        url = m.group(0).replace("&amp;", "&")
        parsed = urlparse(url)
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) < 2:
            continue
        file_key = parts[1]
        # Branch links: /design/<key>/branch/<branchKey>/...
        if len(parts) >= 4 and parts[2] == "branch":
            file_key = parts[3]
        node = parse_qs(parsed.query).get("node-id", [None])[0]
        if node:
            node = node.replace("-", ":")
        links.append(FigmaLink(url=url, file_key=file_key, node_id=node))
    return links


def node_url(file_key: str, node_id: str) -> str:
    return f"https://www.figma.com/design/{file_key}/?node-id={node_id.replace(':', '-')}"


@dataclass
class Screen:
    id: str
    name: str
    document: dict
    components: dict = field(default_factory=dict)   # componentId -> meta
    component_sets: dict = field(default_factory=dict)
    styles: dict = field(default_factory=dict)


class FigmaClient:
    def __init__(self, token: str, timeout: int = 60):
        self.s = requests.Session()
        self.s.headers["X-Figma-Token"] = token
        self.timeout = timeout

    def _get(self, path: str, **params):
        r = self.s.get(f"{API}{path}", params=params, timeout=self.timeout)
        r.raise_for_status()
        return r.json()

    # ---- screens -------------------------------------------------------
    def screen_ids(self, link: FigmaLink, max_screens: int) -> list[str]:
        """Resolve a link to the list of top-level screens (frames) to check."""
        if link.node_id:
            data = self._get(f"/files/{link.file_key}/nodes", ids=link.node_id, depth=1)
            node = data["nodes"][link.node_id]["document"]
            # A page, section or group of screens -> check its frames
            if node["type"] in ("CANVAS", "SECTION", "GROUP"):
                kids = [c["id"] for c in node.get("children", [])
                        if c["type"] in ("FRAME", "COMPONENT", "INSTANCE", "SECTION")]
                return kids[:max_screens]
            return [node["id"]]
        data = self._get(f"/files/{link.file_key}", depth=2)
        page = data["document"]["children"][0]
        kids = [c["id"] for c in page.get("children", []) if c["type"] in ("FRAME", "SECTION")]
        return kids[:max_screens]

    def screens(self, file_key: str, ids: list[str]) -> list[Screen]:
        if not ids:
            return []
        data = self._get(f"/files/{file_key}/nodes", ids=",".join(ids))
        out = []
        for nid in ids:
            n = data["nodes"].get(nid)
            if not n:
                continue
            doc = n["document"]
            out.append(Screen(
                id=nid, name=doc.get("name", nid), document=doc,
                components=n.get("components", {}),
                component_sets=n.get("componentSets", {}),
                styles=n.get("styles", {}),
            ))
        return out

    def render_pngs(self, file_key: str, ids: list[str], scale: float = 1) -> dict[str, str]:
        """Return {node_id: base64 PNG}. Skips any that fail to render."""
        if not ids:
            return {}
        data = self._get(f"/images/{file_key}", ids=",".join(ids), format="png", scale=scale)
        out = {}
        for nid, url in (data.get("images") or {}).items():
            if not url:
                continue
            try:
                img = requests.get(url, timeout=self.timeout)
                img.raise_for_status()
                out[nid] = base64.b64encode(img.content).decode()
            except requests.RequestException:
                continue
        return out

    # ---- design system library ----------------------------------------
    def library_component_keys(self, library_file_keys: list[str]) -> tuple[set[str], set[str]]:
        """Published component keys and names from your design system file(s)."""
        keys, names = set(), set()
        for lk in library_file_keys:
            for kind in ("components", "component_sets"):
                data = self._get(f"/files/{lk}/{kind}")
                for c in data.get("meta", {}).get(kind, []):
                    keys.add(c["key"])
                    names.add(c["name"].strip().lower())
        return keys, names
