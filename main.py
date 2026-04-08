#!/usr/bin/env python3
"""RSS -> Slack notifier. Multi-config: one config file per channel."""

import json
import os
import sys
from pathlib import Path

import feedparser
import requests
import yaml

ROOT = Path(__file__).parent
CONFIGS_DIR = ROOT / "configs"
STATE_DIR = ROOT / "state"


def load_state(state_path):
    if state_path.exists():
        return json.loads(state_path.read_text())
    return {}


def save_state(state_path, state):
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2))


def post_to_slack(webhook_url, payload):
    r = requests.post(webhook_url, json=payload, timeout=10)
    r.raise_for_status()


def extract_thumbnail(entry):
    """Best-effort thumbnail URL extraction from a feedparser entry."""
    thumbs = entry.get("media_thumbnail") or []
    if thumbs and thumbs[0].get("url"):
        return thumbs[0]["url"]
    media = entry.get("media_content") or []
    for m in media:
        url = m.get("url")
        mtype = (m.get("type") or "").lower()
        if url and (not mtype or mtype.startswith("image/")):
            return url
    for link in entry.get("links", []) or []:
        if link.get("rel") == "enclosure" and (
            link.get("type") or ""
        ).startswith("image/"):
            return link.get("href")
    return None


def match_keyword(title, keywords):
    """Return the first keyword found in title (case-insensitive), or None."""
    lowered = title.lower()
    for kw in keywords:
        if kw and kw.lower() in lowered:
            return kw
    return None


def build_payload(name, title, link, entry, rich, prefix):
    """Plain text fallback for non-rich mode, Block Kit for rich mode."""
    head = f"{prefix}\n" if prefix else ""
    body = f"*{name}*\n<{link}|{title}>"
    fallback = head + body
    if not rich:
        return {"text": fallback}

    section = {
        "type": "section",
        "text": {
            "type": "mrkdwn",
            "text": fallback,
        },
    }
    thumb = extract_thumbnail(entry)
    if thumb:
        section["accessory"] = {
            "type": "image",
            "image_url": thumb,
            "alt_text": title,
        }
    return {"text": fallback, "blocks": [section]}


def process_feed(feed_cfg, webhook_url, state, rich, keywords):
    url = feed_cfg["url"]
    name = feed_cfg.get("name", url)
    parsed = feedparser.parse(url)
    if parsed.bozo and not parsed.entries:
        print(
            f"[warn] failed to parse {url}: {parsed.bozo_exception}",
            file=sys.stderr,
        )
        return

    seen = set(state.get(url, []))
    new_ids = []
    new_entries = []
    for entry in parsed.entries:
        eid = entry.get("id") or entry.get("link") or entry.get("title")
        if not eid:
            continue
        new_ids.append(eid)
        if eid not in seen:
            new_entries.append(entry)

    # First run: don't flood — just record current state.
    if url not in state:
        state[url] = new_ids
        print(f"[init] {name}: recorded {len(new_ids)} entries (no notify)")
        return

    for entry in reversed(new_entries):  # oldest first
        title = entry.get("title", "(no title)")
        link = entry.get("link", "")
        matched = match_keyword(title, keywords)
        prefix = f"[RSS NOTIFY] {matched}" if matched else ""
        payload = build_payload(name, title, link, entry, rich, prefix)
        try:
            post_to_slack(webhook_url, payload)
            print(f"[sent] {name}: {title}")
        except Exception as e:
            print(f"[error] post failed: {e}", file=sys.stderr)
            return  # keep state so we retry next run

    state[url] = new_ids[:500]


def process_config(config_path):
    cfg = yaml.safe_load(config_path.read_text())
    label = cfg.get("name", config_path.stem)

    webhook_env = cfg.get("webhook_env", "SLACK_WEBHOOK_URL")
    webhook_url = os.environ.get(webhook_env)
    if not webhook_url:
        print(
            f"[skip] {label}: env var {webhook_env} is not set",
            file=sys.stderr,
        )
        return

    rich = bool(cfg.get("rich", False))
    keywords = cfg.get("keywords") or []
    state_path = STATE_DIR / f"{config_path.stem}.json"
    state = load_state(state_path)

    print(
        f"[config] {label} ({config_path.name}) "
        f"rich={rich} keywords={len(keywords)}"
    )
    for feed_cfg in cfg.get("feeds", []):
        try:
            process_feed(feed_cfg, webhook_url, state, rich, keywords)
        except Exception as e:
            print(f"[error] {feed_cfg.get('url')}: {e}", file=sys.stderr)

    save_state(state_path, state)


def main():
    if not CONFIGS_DIR.is_dir():
        print(f"error: {CONFIGS_DIR} not found", file=sys.stderr)
        sys.exit(1)

    config_files = sorted(CONFIGS_DIR.glob("*.yaml"))
    if not config_files:
        print(f"error: no *.yaml in {CONFIGS_DIR}", file=sys.stderr)
        sys.exit(1)

    for config_path in config_files:
        try:
            process_config(config_path)
        except Exception as e:
            print(f"[error] {config_path.name}: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
