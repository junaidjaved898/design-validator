"""Design validator Slack bot.

Post a Figma link in the watched channel -> the bot validates it and replies in a thread.
"""
from __future__ import annotations

import logging
import os
from concurrent.futures import ThreadPoolExecutor

import requests
from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from validator.checks import ds_compliance, prototype_graph
from validator.figma_client import FigmaClient, FigmaLink, find_figma_links
from validator.report import build_blocks, verdict
from validator.reviewer import review

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("design-validator")

CHANNEL = os.environ.get("DESIGN_CHANNEL", "design-validator").lstrip("#")
LIBRARY_KEYS = [k.strip() for k in os.environ.get("FIGMA_LIBRARY_FILE_KEYS", "").split(",") if k.strip()]
MAX_SCREENS = int(os.environ.get("MAX_SCREENS", "12"))

app = App(token=os.environ["SLACK_BOT_TOKEN"])
figma = FigmaClient(os.environ["FIGMA_TOKEN"])
pool = ThreadPoolExecutor(max_workers=3)
_channel_names: dict[str, str] = {}
_library_cache: tuple[set, set] | None = None


def channel_name(client, channel_id: str) -> str:
    if channel_id not in _channel_names:
        info = client.conversations_info(channel=channel_id)
        _channel_names[channel_id] = info["channel"]["name"]
    return _channel_names[channel_id]


def library() -> tuple[set, set]:
    global _library_cache
    if _library_cache is None:
        _library_cache = figma.library_component_keys(LIBRARY_KEYS) if LIBRARY_KEYS else (set(), set())
        log.info("Loaded %d library components", len(_library_cache[0]))
    return _library_cache


def validate(link: FigmaLink, note: str):
    """Run every check. Returns (n_screens, summary, issues, skipped)."""
    skipped: list[str] = []
    ids = figma.screen_ids(link, MAX_SCREENS)
    screens = figma.screens(link.file_key, ids)
    if not screens:
        raise ValueError("No frames found at that link. Link to a page, section or frame.")
    if len(ids) == MAX_SCREENS:
        skipped.append(f"only the first {MAX_SCREENS} screens were checked")

    lib_keys, lib_names = library()
    if not lib_keys:
        skipped.append("library check (set FIGMA_LIBRARY_FILE_KEYS)")
    issues = ds_compliance(screens, lib_keys, lib_names)

    graph = prototype_graph(screens)
    images = figma.render_pngs(link.file_key, [s.id for s in screens])

    summary = ""
    try:
        summary, ai_issues = review(screens, images, graph, issues, note)
        issues += ai_issues
    except Exception as e:  # keep the deterministic results even if the AI step fails
        log.exception("AI review failed")
        skipped.append(f"AI review failed ({type(e).__name__})")
    return len(screens), summary, issues, skipped


def handle(client, channel: str, ts: str, text: str, link: FigmaLink):
    def react(name, remove=None):
        try:
            if remove:
                client.reactions_remove(channel=channel, timestamp=ts, name=remove)
            client.reactions_add(channel=channel, timestamp=ts, name=name)
        except Exception:
            pass

    react("eyes")
    try:
        n, summary, issues, skipped = validate(link, text)
        title, blocks = build_blocks(link.file_key, link.url, n, summary, issues, skipped)
        client.chat_postMessage(channel=channel, thread_ts=ts, text=title, blocks=blocks,
                                unfurl_links=False)
        react({"block": "x", "warn": "warning", "pass": "white_check_mark"}[verdict(issues)], "eyes")
    except requests.HTTPError as e:
        code = e.response.status_code if e.response is not None else "?"
        hint = {403: "The bot's Figma account can't open this file. Share the file with it.",
                404: "File or frame not found. Check the link."}.get(code, f"Figma returned {code}.")
        client.chat_postMessage(channel=channel, thread_ts=ts, text=f":warning: {hint}")
        react("warning", "eyes")
    except Exception as e:
        log.exception("Validation failed")
        client.chat_postMessage(channel=channel, thread_ts=ts,
                                text=f":warning: Couldn't validate this design: {e}")
        react("warning", "eyes")


@app.event("message")
def on_message(event, client):
    # Ignore bots, edits, deletes and thread replies (so the bot never loops on itself)
    if event.get("bot_id") or event.get("subtype") or event.get("thread_ts"):
        return
    if channel_name(client, event["channel"]) != CHANNEL:
        return
    text = event.get("text", "")
    links = find_figma_links(text)
    if not links:
        return
    for link in links[:3]:
        log.info("Validating %s", link.url)
        pool.submit(handle, client, event["channel"], event["ts"], text, link)


if __name__ == "__main__":
    log.info("Watching #%s for Figma links", CHANNEL)
    SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start()
