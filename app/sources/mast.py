"""Poller for newly public science observations in MAST (STScI)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from urllib.parse import quote_plus

import requests

from app.models import ReleaseItem

logger = logging.getLogger(__name__)

MAST_API_URL = "https://mast.stsci.edu/api/v0/invoke"
MAST_COLLECTIONS = ["JWST", "HST", "TESS", "ROMAN"]
REQUEST_TIMEOUT = 30
USER_AGENT = "telescope-notifier/1.0 (+https://mast.stsci.edu)"


def unix_to_mjd(unix_ts: float) -> float:
    """Convert a POSIX UTC timestamp to Modified Julian Date (MJD)."""
    return unix_ts / 86400.0 + 40587.0


def fetch_mast_releases(
    session: requests.Session,
    lookback_hours: int = 24,
    collections: list[str] | None = None,
) -> list[ReleaseItem]:
    """Query MAST CAOM for image observations whose public release fell in the lookback window."""
    now_ts = datetime.now(timezone.utc).timestamp()
    max_mjd = unix_to_mjd(now_ts)
    min_mjd = unix_to_mjd(now_ts - lookback_hours * 3600)

    payload = {
        "service": "Mast.Caom.Filtered",
        "format": "json",
        "params": {
            "columns": (
                "obsid,obs_collection,obs_id,target_name,instrument_name,"
                "filters,calib_level,t_obs_release,jpegURL"
            ),
            "filters": [
                {
                    "paramName": "obs_collection",
                    "values": collections or MAST_COLLECTIONS,
                },
                {
                    "paramName": "dataproduct_type",
                    "values": ["image"],
                },
                {
                    "paramName": "t_obs_release",
                    "values": [{"min": min_mjd, "max": max_mjd}],
                },
            ],
        },
        "pagesize": 200,
        "page": 1,
    }

    resp = session.post(
        MAST_API_URL,
        data={"request": json.dumps(payload)},
        headers={"User-Agent": USER_AGENT},
        timeout=REQUEST_TIMEOUT,
    )
    resp.raise_for_status()
    body = resp.json()

    if body.get("status") not in (None, "COMPLETE"):
        logger.warning("MAST API returned status %s: %s", body.get("status"), body.get("msg"))

    items: list[ReleaseItem] = []
    for row in body.get("data", []):
        obs_collection = str(row.get("obs_collection") or "").upper()
        obsid = row.get("obsid")
        obs_id = str(row.get("obs_id") or obsid or "")
        if not obsid or obs_collection not in MAST_COLLECTIONS:
            continue

        target = str(row.get("target_name") or "Unknown target")
        instrument = str(row.get("instrument_name") or "Unknown instrument")
        filters = str(row.get("filters") or "")
        calib_level = str(row.get("calib_level") or "")
        jpeg_url = row.get("jpegURL")
        if jpeg_url and str(jpeg_url).startswith("mast:"):
            jpeg_url = f"https://mast.stsci.edu/api/v0.1/Download/file?uri={quote_plus(str(jpeg_url))}"

        portal_url = (
            "https://mast.stsci.edu/portal/Mashup/Clients/Mast/Portal.html"
            f"?searchQuery={quote_plus(obs_id)}"
        )

        items.append(
            ReleaseItem(
                source="mast_caom",
                item_id=str(obsid),
                telescope=obs_collection,
                kind="mast",
                title=f"{target} ({obs_id})",
                url=portal_url,
                description=f"Instrument: {instrument}" + (f" | Filters: {filters}" if filters else ""),
                image_url=str(jpeg_url) if jpeg_url else None,
                metadata={
                    "instrument": instrument,
                    "calib_level": calib_level,
                    "target": target,
                },
            )
        )
    return items
