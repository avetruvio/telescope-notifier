"""Main entrypoint for the telescope release notifier."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time

import requests

from app.discord import dispatch_notifications
from app.models import ReleaseItem
from app.sources.mast import fetch_mast_releases
from app.sources.public import fetch_all_public_releases
from app.state import StateStore

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("telescope-notifier")

_RUNNING = True


def _handle_signal(signum: int, _frame: object) -> None:
    global _RUNNING
    logger.info("Received signal %s; shutting down after current cycle.", signum)
    _RUNNING = False


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def run_once(
    store: StateStore,
    session: requests.Session,
    public_webhook: str,
    mast_webhook: str | None,
    enable_public: bool,
    enable_mast: bool,
    mast_lookback_hours: int,
    notify_on_first_run: bool,
) -> int:
    """Poll configured sources, notify Discord for unseen items, and update state."""
    first_run = store.is_empty()
    candidates: list[ReleaseItem] = []

    if enable_public:
        candidates.extend(fetch_all_public_releases(session))
    if enable_mast:
        try:
            candidates.extend(fetch_mast_releases(session, lookback_hours=mast_lookback_hours))
        except Exception as exc:
            logger.warning("MAST poller failed: %s", exc)

    unseen = [item for item in candidates if not store.is_seen(item.source, item.item_id)]
    if not unseen:
        logger.info("Checked %d items; no new releases.", len(candidates))
        return 0

    if first_run and not notify_on_first_run:
        for item in unseen:
            store.mark_seen(item.source, item.item_id)
        logger.info("First run: seeded %d existing items without notifying.", len(unseen))
        return 0

    sent = dispatch_notifications(
        session=session,
        items=unseen,
        public_webhook_url=public_webhook,
        mast_webhook_url=mast_webhook,
    )
    for item in unseen:
        store.mark_seen(item.source, item.item_id)

    logger.info("Dispatched %d notification(s) for %d new release(s).", sent, len(unseen))
    return sent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Space telescope release notifier for Discord.")
    parser.add_argument("--once", action="store_true", help="Run a single poll cycle and exit.")
    args = parser.parse_args(argv)

    webhook_url = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
    if not webhook_url or "REPLACE_ME" in webhook_url:
        logger.error("DISCORD_WEBHOOK_URL must be set to a valid Discord webhook URL.")
        return 1

    mast_webhook_url = os.getenv("DISCORD_MAST_WEBHOOK_URL", "").strip() or None
    db_path = os.getenv("STATE_DB_PATH", "/data/state.db")
    poll_interval = int(os.getenv("POLL_INTERVAL_SECONDS", "1800"))
    enable_public = _env_bool("ENABLE_PUBLIC", True)
    enable_mast = _env_bool("ENABLE_MAST", True)
    mast_lookback_hours = int(os.getenv("MAST_LOOKBACK_HOURS", "24"))
    notify_on_first_run = _env_bool("NOTIFY_ON_FIRST_RUN", False)

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    store = StateStore(db_path)
    session = requests.Session()

    try:
        while _RUNNING:
            try:
                run_once(
                    store=store,
                    session=session,
                    public_webhook=webhook_url,
                    mast_webhook=mast_webhook_url,
                    enable_public=enable_public,
                    enable_mast=enable_mast,
                    mast_lookback_hours=mast_lookback_hours,
                    notify_on_first_run=notify_on_first_run,
                )
            except Exception as exc:
                logger.exception("Unhandled error during poll cycle: %s", exc)

            if args.once or not _RUNNING:
                break

            for _ in range(poll_interval):
                if not _RUNNING:
                    break
                time.sleep(1)
    finally:
        session.close()
        store.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
