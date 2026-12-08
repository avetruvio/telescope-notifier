"""Unit tests for telescope-notifier."""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from app.discord import build_item_embed, dispatch_notifications, format_category_tag
from app.main import run_once
from app.models import ReleaseItem
from app.sources.mast import fetch_mast_releases, unix_to_mjd
from app.sources.public import fetch_esa_galleries, fetch_flickr_jwst, fetch_nasa_image_library
from app.state import StateStore


class StateStoreTests(unittest.TestCase):
    def test_seed_and_dedup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = StateStore(os.path.join(tmp, "state.db"))
            self.assertTrue(store.is_empty())
            self.assertFalse(store.is_seen("esa_webb", "weic2401a"))

            store.mark_seen("esa_webb", "weic2401a")
            self.assertFalse(store.is_empty())
            self.assertTrue(store.is_seen("esa_webb", "weic2401a"))
            store.close()


class MastTests(unittest.TestCase):
    def test_unix_to_mjd(self) -> None:
        # 2024-01-01T00:00:00Z = 1704067200 -> MJD 60310.0
        self.assertAlmostEqual(unix_to_mjd(1704067200.0), 60310.0, places=5)

    def test_fetch_mast_releases(self) -> None:
        session = MagicMock()
        resp = MagicMock()
        resp.json.return_value = {
            "status": "COMPLETE",
            "data": [
                {
                    "obsid": 12345,
                    "obs_collection": "ROMAN",
                    "obs_id": "r0000101001",
                    "target_name": "CARINA-NEBULA",
                    "instrument_name": "WFI",
                    "filters": "F158",
                    "calib_level": 3,
                    "jpegURL": "mast:ROMAN/product/r00001.jpg",
                }
            ],
        }
        session.post.return_value = resp

        items = fetch_mast_releases(session, lookback_hours=24)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].telescope, "ROMAN")
        self.assertEqual(items[0].item_id, "12345")
        self.assertIn("Download/file", items[0].image_url or "")


class PublicSourceTests(unittest.TestCase):
    def test_fetch_flickr_jwst(self) -> None:
        atom_xml = b"""<?xml version="1.0" encoding="utf-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <title>Webb Captures Deep Field</title>
            <id>tag:flickr.com,2005:/photo/999</id>
            <link rel="alternate" type="text/html" href="https://flickr.com/p/999"/>
            <link rel="enclosure" type="image/jpeg" href="https://live.staticflickr.com/999.jpg"/>
            <summary>&lt;p&gt;New infrared view.&lt;/p&gt;</summary>
          </entry>
        </feed>"""
        session = MagicMock()
        resp = MagicMock()
        resp.content = atom_xml
        session.get.return_value = resp

        items = fetch_flickr_jwst(session)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].telescope, "JWST")
        self.assertEqual(items[0].image_url, "https://live.staticflickr.com/999.jpg")
        self.assertEqual(items[0].description, "New infrared view.")

    def test_fetch_esa_galleries(self) -> None:
        html = '<a href="/images/weic2601a/"><img src="/media/weic2601a.jpg" alt="Nebula Mosaic"></a>'
        session = MagicMock()
        resp = MagicMock()
        resp.text = html
        session.get.return_value = resp

        items = fetch_esa_galleries(session)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].item_id, "weic2601a")
        self.assertEqual(items[0].title, "Nebula Mosaic")

    def test_fetch_nasa_image_library(self) -> None:
        session = MagicMock()
        resp = MagicMock()
        resp.json.return_value = {
            "collection": {
                "items": [
                    {
                        "data": [
                            {
                                "nasa_id": "GSFC_20261207_Roman",
                                "title": "Roman First Light",
                                "description": "Milky Way core.",
                                "date_created": "2026-12-07T12:00:00Z",
                            }
                        ],
                        "links": [{"rel": "preview", "href": "https://images-assets.nasa.gov/roman.jpg"}],
                    }
                ]
            }
        }
        session.get.return_value = resp

        items = fetch_nasa_image_library(session)
        self.assertEqual(len(items), 4)
        self.assertEqual(items[0].item_id, "GSFC_20261207_Roman")


class DispatchAndMainTests(unittest.TestCase):
    def test_category_tags_in_embed(self) -> None:
        pub = ReleaseItem(
            source="esa_webb",
            item_id="weic2601a",
            telescope="JWST",
            kind="public",
            title="Deep Field",
            url="https://esawebb.org/images/weic2601a/",
        )
        self.assertEqual(format_category_tag(pub), "Public Release")
        pub_embed = build_item_embed(pub)
        self.assertTrue(pub_embed["title"].startswith("[Public Release] "))
        self.assertEqual(pub_embed["fields"][0]["value"], "`Public Release`")

        mast_l2 = ReleaseItem(
            source="mast_caom",
            item_id="999",
            telescope="HST",
            kind="mast",
            title="M31",
            url="https://mast.stsci.edu/",
            metadata={"calib_level": "2"},
        )
        self.assertEqual(format_category_tag(mast_l2), "MAST Calibrated (L2)")
        mast_embed = build_item_embed(mast_l2)
        self.assertTrue(mast_embed["title"].startswith("[MAST Calibrated (L2)] "))

    @patch("app.discord.time.sleep", return_value=None)
    def test_mast_batching_and_rate_limit(self, _sleep: MagicMock) -> None:
        items = [
            ReleaseItem(
                source="mast_caom",
                item_id=str(i),
                telescope="TESS",
                kind="mast",
                title=f"Target {i}",
                url="https://mast.stsci.edu/",
                metadata={"target": f"TIC-{i}", "instrument": "TESS"},
            )
            for i in range(5)
        ]

        session = MagicMock()
        rate_limited = MagicMock(status_code=429)
        rate_limited.json.return_value = {"retry_after": 0.1}
        ok = MagicMock(status_code=204)
        session.post.side_effect = [rate_limited, ok]

        sent = dispatch_notifications(session, items, "https://discord.com/api/webhooks/1/a")
        self.assertEqual(sent, 1)
        payload = session.post.call_args.kwargs["json"]
        self.assertIn("5 new TESS science observations", payload["embeds"][0]["title"])

    @patch("app.main.dispatch_notifications", return_value=1)
    @patch("app.main.fetch_all_public_releases")
    def test_first_run_seeds_without_notifying(
        self, mock_public: MagicMock, mock_dispatch: MagicMock
    ) -> None:
        mock_public.return_value = [
            ReleaseItem(
                source="esa_webb",
                item_id="weic2601a",
                telescope="JWST",
                kind="public",
                title="Test",
                url="https://esawebb.org/images/weic2601a/",
            )
        ]
        with tempfile.TemporaryDirectory() as tmp:
            store = StateStore(os.path.join(tmp, "state.db"))
            session = MagicMock()

            sent_first = run_once(
                store=store,
                session=session,
                public_webhook="https://discord.com/api/webhooks/1/a",
                mast_webhook=None,
                enable_public=True,
                enable_mast=False,
                mast_lookback_hours=24,
                notify_on_first_run=False,
            )
            self.assertEqual(sent_first, 0)
            mock_dispatch.assert_not_called()
            self.assertTrue(store.is_seen("esa_webb", "weic2601a"))

            # Subsequent run with same item also sends nothing
            sent_second = run_once(
                store=store,
                session=session,
                public_webhook="https://discord.com/api/webhooks/1/a",
                mast_webhook=None,
                enable_public=True,
                enable_mast=False,
                mast_lookback_hours=24,
                notify_on_first_run=False,
            )
            self.assertEqual(sent_second, 0)
            store.close()


if __name__ == "__main__":
    unittest.main()
