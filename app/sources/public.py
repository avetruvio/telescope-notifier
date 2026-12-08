"""Pollers for public press-release telescope image galleries and feeds."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from html import unescape
from typing import Iterable

import feedparser
import requests

from app.models import ReleaseItem

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 20
USER_AGENT = "telescope-notifier/1.0 (+https://mast.stsci.edu)"

FLICKR_JWST_FEED = (
    "https://www.flickr.com/services/feeds/photos_public.gne"
    "?id=50785054@N03&lang=en-us&format=atom"
)

ESA_GALLERIES = [
    ("esa_webb", "JWST", "https://esawebb.org", "/images/"),
    ("esa_hubble", "HST", "https://esahubble.org", "/images/"),
]

NASA_IMAGE_QUERIES = [
    ("ROMAN", "Nancy Grace Roman Space Telescope"),
    ("JWST", "James Webb Space Telescope"),
    ("HST", "Hubble Space Telescope"),
    ("TESS", "Transiting Exoplanet Survey Satellite"),
]

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_ESA_CARD_RE = re.compile(
    r'href="(?P<path>/images/(?P<slug>[a-zA-Z0-9_-]+)/)"[^>]*>.*?'
    r'(?:<img[^>]+src="(?P<img>[^"]+)"[^>]*alt="(?P<alt>[^"]*)")?',
    re.DOTALL,
)


def _strip_html(text: str) -> str:
    cleaned = _HTML_TAG_RE.sub(" ", unescape(text or ""))
    return " ".join(cleaned.split())[:350]


def fetch_flickr_jwst(session: requests.Session) -> list[ReleaseItem]:
    """Fetch recent public JWST releases from the official NASA/ESA Flickr Atom feed."""
    resp = session.get(
        FLICKR_JWST_FEED,
        headers={"User-Agent": USER_AGENT},
        timeout=REQUEST_TIMEOUT,
    )
    resp.raise_for_status()
    parsed = feedparser.parse(resp.content)
    items: list[ReleaseItem] = []

    for entry in parsed.entries[:15]:
        entry_id = entry.get("id") or entry.get("link")
        if not entry_id:
            continue
        image_url = None
        for link in entry.get("links", []):
            if link.get("rel") == "enclosure" and str(link.get("type", "")).startswith("image/"):
                image_url = link.get("href")
                break
        items.append(
            ReleaseItem(
                source="flickr_jwst",
                item_id=str(entry_id),
                telescope="JWST",
                kind="public",
                title=entry.get("title", "JWST Image Release"),
                url=entry.get("link", "https://www.flickr.com/photos/nasawebbtelescope/"),
                description=_strip_html(entry.get("summary", "")),
                image_url=image_url,
                published_at=entry.get("published") or entry.get("updated"),
            )
        )
    return items


def fetch_esa_galleries(session: requests.Session) -> list[ReleaseItem]:
    """Fetch recent releases from ESA/Webb and ESA/Hubble image galleries."""
    items: list[ReleaseItem] = []
    for source_name, telescope, base_url, path in ESA_GALLERIES:
        try:
            resp = session.get(
                f"{base_url}{path}",
                headers={"User-Agent": USER_AGENT},
                timeout=REQUEST_TIMEOUT,
            )
            resp.raise_for_status()
            seen_slugs: set[str] = set()
            for match in _ESA_CARD_RE.finditer(resp.text):
                slug = match.group("slug")
                if slug in seen_slugs or slug in {"archive", "page"}:
                    continue
                seen_slugs.add(slug)
                img = match.group("img")
                if img and img.startswith("/"):
                    img = f"{base_url}{img}"
                alt = unescape(match.group("alt") or "").strip()
                items.append(
                    ReleaseItem(
                        source=source_name,
                        item_id=slug,
                        telescope=telescope,
                        kind="public",
                        title=alt or f"{telescope} Release {slug}",
                        url=f"{base_url}{match.group('path')}",
                        image_url=img,
                    )
                )
                if len(seen_slugs) >= 12:
                    break
        except Exception as exc:
            logger.warning("Failed polling %s (%s): %s", source_name, base_url, exc)
    return items


def fetch_nasa_image_library(session: requests.Session) -> list[ReleaseItem]:
    """Fetch recent public releases from the NASA Image and Video Library API."""
    items: list[ReleaseItem] = []
    current_year = datetime.now(timezone.utc).year

    for telescope, query in NASA_IMAGE_QUERIES:
        try:
            resp = session.get(
                "https://images-api.nasa.gov/search",
                params={
                    "q": query,
                    "media_type": "image",
                    "year_start": str(current_year),
                    "page_size": "10",
                },
                headers={"User-Agent": USER_AGENT},
                timeout=REQUEST_TIMEOUT,
            )
            resp.raise_for_status()
            collection = resp.json().get("collection", {})
            for entry in collection.get("items", []):
                data_list = entry.get("data") or []
                if not data_list:
                    continue
                meta = data_list[0]
                nasa_id = meta.get("nasa_id")
                if not nasa_id:
                    continue
                image_url = None
                for link in entry.get("links") or []:
                    if link.get("rel") == "preview" and link.get("href"):
                        image_url = link["href"]
                        break
                items.append(
                    ReleaseItem(
                        source=f"nasa_images_{telescope.lower()}",
                        item_id=str(nasa_id),
                        telescope=telescope,
                        kind="public",
                        title=meta.get("title", nasa_id),
                        url=f"https://images.nasa.gov/details/{nasa_id}",
                        description=_strip_html(meta.get("description", "")),
                        image_url=image_url,
                        published_at=meta.get("date_created"),
                    )
                )
        except Exception as exc:
            logger.warning("Failed polling NASA Image Library for %s: %s", telescope, exc)
    return items


def fetch_all_public_releases(session: requests.Session) -> list[ReleaseItem]:
    """Collect recent public releases across all configured public sources."""
    collected: list[ReleaseItem] = []
    for fetcher in (fetch_flickr_jwst, fetch_esa_galleries, fetch_nasa_image_library):
        try:
            collected.extend(fetcher(session))
        except Exception as exc:
            logger.warning("Public fetcher %s failed: %s", fetcher.__name__, exc)
    return collected
