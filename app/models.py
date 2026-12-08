"""Shared data models and telescope metadata."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

TELESCOPE_META = {
    "JWST": {"name": "James Webb (JWST)", "color": 0xD4AF37},
    "HST": {"name": "Hubble (HST)", "color": 0x3B82F6},
    "ROMAN": {"name": "Nancy Grace Roman", "color": 0x8B5CF6},
    "TESS": {"name": "TESS", "color": 0x14B8A6},
}


@dataclass(frozen=True)
class ReleaseItem:
    """Represents a newly released public image or MAST science observation."""

    source: str
    item_id: str
    telescope: str
    kind: str  # "public" or "mast"
    title: str
    url: str
    description: str = ""
    image_url: Optional[str] = None
    published_at: Optional[str] = None
    metadata: dict[str, str] = field(default_factory=dict)
