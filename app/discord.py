"""Discord webhook notification formatter and sender."""

from __future__ import annotations

import logging
import time
from collections import defaultdict

import requests

from app.models import TELESCOPE_META, ReleaseItem

logger = logging.getLogger(__name__)

MAX_INDIVIDUAL_MAST_PER_TELESCOPE = 3
REQUEST_TIMEOUT = 15


def _post_webhook(session: requests.Session, webhook_url: str, payload: dict) -> None:
    """POST a payload to Discord, respecting 429 rate limits."""
    for attempt in range(4):
        resp = session.post(webhook_url, json=payload, timeout=REQUEST_TIMEOUT)
        if resp.status_code == 429:
            retry_after = 2.0
            try:
                retry_after = float(resp.json().get("retry_after", retry_after))
            except Exception:
                pass
            logger.warning("Discord rate-limited; sleeping %.2fs", retry_after)
            time.sleep(retry_after + 0.1)
            continue
        resp.raise_for_status()
        return
    raise RuntimeError("Exceeded Discord webhook retry attempts after rate limiting")


def format_category_tag(item: ReleaseItem) -> str:
    """Return a human-readable category tag for a release item."""
    if item.kind == "public":
        return "Public Release"

    calib_level = str(item.metadata.get("calib_level", "")).strip()
    if calib_level == "1":
        return "MAST Raw (L1)"
    if calib_level == "2":
        return "MAST Calibrated (L2)"
    if calib_level in {"3", "4"}:
        return f"MAST Science Product (L{calib_level})"
    return "MAST Science"


def build_item_embed(item: ReleaseItem) -> dict:
    """Build a Discord embed dict for a single ReleaseItem."""
    meta = TELESCOPE_META.get(item.telescope, {"name": item.telescope, "color": 0x64748B})
    tag = format_category_tag(item)

    embed: dict = {
        "title": f"[{tag}] {item.title}"[:256],
        "url": item.url,
        "color": meta["color"],
        "author": {"name": f"{meta['name']} • {tag}"},
        "fields": [
            {"name": "Category", "value": f"`{tag}`", "inline": True},
            {"name": "Telescope", "value": meta["name"], "inline": True},
        ],
        "footer": {"text": f"Source: {item.source}"},
    }
    if item.description:
        embed["description"] = item.description[:1000]
    if item.image_url:
        embed["image"] = {"url": item.image_url}
    if item.published_at:
        embed["timestamp"] = item.published_at
    return embed


def build_mast_summary_embed(telescope: str, items: list[ReleaseItem]) -> dict:
    """Build a summary Discord embed for a large MAST science batch."""
    meta = TELESCOPE_META.get(telescope, {"name": telescope, "color": 0x64748B})
    tag = "MAST Science Batch"
    targets = sorted({i.metadata.get("target", "Unknown") for i in items})
    instruments = sorted({i.metadata.get("instrument", "Unknown") for i in items})

    target_preview = ", ".join(targets[:8])
    if len(targets) > 8:
        target_preview += f", +{len(targets) - 8} more"

    return {
        "title": f"[{tag}] {len(items)} new {meta['name']} science observations released"[:256],
        "url": "https://mast.stsci.edu/portal/Mashup/Clients/Mast/Portal.html",
        "color": meta["color"],
        "author": {"name": f"{meta['name']} • {tag}"},
        "fields": [
            {"name": "Category", "value": f"`{tag}`", "inline": True},
            {"name": "Telescope", "value": meta["name"], "inline": True},
        ],
        "description": (
            f"**Targets:** {target_preview}\n"
            f"**Instruments:** {', '.join(instruments[:6])}"
        ),
        "footer": {"text": "Source: mast_caom (batched)"},
    }


def dispatch_notifications(
    session: requests.Session,
    items: list[ReleaseItem],
    public_webhook_url: str,
    mast_webhook_url: str | None = None,
) -> int:
    """Send Discord notifications for new items, batching large MAST drops."""
    if not items:
        return 0

    mast_target_url = mast_webhook_url or public_webhook_url
    sent_count = 0

    public_items = [i for i in items if i.kind == "public"]
    mast_items = [i for i in items if i.kind == "mast"]

    for item in public_items:
        _post_webhook(session, public_webhook_url, {"embeds": [build_item_embed(item)]})
        sent_count += 1
        time.sleep(0.4)

    mast_by_scope: dict[str, list[ReleaseItem]] = defaultdict(list)
    for item in mast_items:
        mast_by_scope[item.telescope].append(item)

    for telescope, group in mast_by_scope.items():
        if len(group) <= MAX_INDIVIDUAL_MAST_PER_TELESCOPE:
            for item in group:
                _post_webhook(session, mast_target_url, {"embeds": [build_item_embed(item)]})
                sent_count += 1
                time.sleep(0.4)
        else:
            _post_webhook(
                session,
                mast_target_url,
                {"embeds": [build_mast_summary_embed(telescope, group)]},
            )
            sent_count += 1
            time.sleep(0.4)

    return sent_count
