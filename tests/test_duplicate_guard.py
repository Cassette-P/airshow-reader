"""Unit tests for the 3-layer duplicate audio / transcript guard.

Covers:
1. Layer 0 (rss.py): Pre-download RSS duplicate-enclosure detection in filter_new_episodes.
2. Layer 1 (storage.py + runner.py): Post-Channel-B / cache transcript 4-gram containment gate.
3. Layer 2 (validate_data.py): Cross-episode duplicate transcript hard error in strict validation.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from pipeline import rss, runner, storage
import validate_data


def _make_singapore_transcript() -> list[dict]:
    """Generate a realistic multi-segment transcript about Singapore Airlines (>100 unique 4-grams)."""
    paragraphs = [
        "Welcome back to The Air Show, the podcast where we talk about what happens in the business of the sky.",
        "All right, we have a full house this week guys, and as we sit here on November eighteenth recording, the FAA ground stop was traced to rural Arkansas.",
        "Singapore Airlines unveiled its refreshed widebody cabins for retrofitted Airbus A350 aircraft and future Boeing 777-9 deliveries across three separate studios.",
        "PriestmanGoode handled first class, Designworks styled business class with grey and yellow trim, and Factorydesign built economy without a unified palette.",
        "Industry executives at the Skift Aviation Forum questioned why business class reminded travelers of low-cost subsidiary Scoot rather than classic flagship luxury.",
        "Changing seat fabrics or finish materials triggers lengthy regulatory recertification tests that can easily add another twelve months of schedule slippage.",
        "Meanwhile Emirates and Qatar Airways expanded to over forty European gateways, eroding Singapore's traditional Kangaroo Route connecting advantage to Australia.",
        "Ultra-long-range A350-900ULR jets carry only one hundred thirty-two seats after reconfiguration, leaving North American capacity constrained until 777X arrives.",
        "At the same time Scoot replaced mainline and SilkAir across seventeen Southeast Asian regional markets, diluting consistent premium connecting journeys.",
    ]
    return [
        {"id": i + 1, "start_sec": 2 + i * 30, "speaker": "Jon Ostrower", "en": p, "zh": f"第 {i + 1} 段。"}
        for i, p in enumerate(paragraphs)
    ]


def _make_jsx_transcript() -> list[dict]:
    """Generate a realistic distinct multi-segment transcript about JSX acquiring New Pacific (>100 unique 4-grams)."""
    paragraphs = [
        "Welcome back to The Air Show, the podcast where we talk about what happens in the business of the sky.",
        "Today we are unpacking surprising news from the semi-private aviation sector: Dallas-based public charter operator JSX has quietly acquired New Pacific Airlines.",
        "New Pacific previously operated scheduled flights out of Anchorage and Ontario California before suspending commercial passenger service and entering distress.",
        "The primary prize in this transaction is not aircraft or terminal leases, but New Pacific's active Federal Aviation Administration Part 121 air carrier certificate.",
        "For years JSX relied on Part 135 public charter rules capped at thirty passenger seats, drawing fierce lobbying opposition from major airline unions.",
        "Holding a Part 121 operating certificate opens a parallel strategic path allowing forty-two seat Embraer regional jets and expanded scheduled route authority.",
        "However running a dual certificate operation adds dispatcher compliance overhead, crew training complexity, and airport security screening trade-offs.",
        "We debate whether scaling seat count beyond thirty threatens the frictionless private terminal boarding experience that loyal JSX flyers gladly pay for.",
        "Finally we examine which western leisure hubs and secondary business corridors could support larger gauge aircraft without inviting legacy carrier retaliation.",
    ]
    return [
        {"id": i + 1, "start_sec": 2 + i * 30, "speaker": "Brian Sumers", "en": p, "zh": f"第 {i + 1} 段。"}
        for i, p in enumerate(paragraphs)
    ]


class TestRssDuplicateEnclosureGuard(unittest.TestCase):
    """Layer 0: Pre-download RSS duplicate-enclosure guard in rss.py."""

    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="test_rss_dup_"))
        self.docs_data = self.tmp_dir / "docs" / "data"
        self.show_dir = self.docs_data / "airshow"
        self.show_dir.mkdir(parents=True, exist_ok=True)
        self.show = {
            "id": "airshow",
            "title": "The Air Show",
            "rss_url": "https://feeds.buzzsprout.com/2329718.rss",
            "default_max_age_days": 7,
        }
        self.now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _write_index(self, guids: list[str]) -> None:
        index_data = {
            "schema_version": "3.0",
            "show_id": "airshow",
            "episodes": [{"guid": g} for g in guids],
        }
        (self.show_dir / "index.json").write_text(json.dumps(index_data), encoding="utf-8")

    def _make_entry(self, guid: str, title: str, length: str, duration: str) -> dict:
        return {
            "id": guid,
            "title": title,
            "published": self.now_iso,
            "itunes_duration": duration,
            "enclosures": [
                {
                    "href": f"https://www.buzzsprout.com/2329718/episodes/{guid}.mp3",
                    "type": "audio/mpeg",
                    "length": length,
                }
            ],
        }

    def test_skips_new_entry_matching_existing_enclosure_length_and_duration(self):
        """Reproduces Buzzsprout-20217329 accidentally carrying Buzzsprout-20148830's MP3."""
        self._write_index(["Buzzsprout-20148830"])
        feed_entries = [
            self._make_entry("Buzzsprout-20217329", "JSX Buys Another Airline", "25460701", "2119"),
            self._make_entry("Buzzsprout-20148830", "Singapore's Brand and Network Struggles", "25460701", "2119"),
        ]
        with patch.object(rss, "DOCS_DATA_DIR", self.docs_data):
            selected = rss.filter_new_episodes(feed_entries, show=self.show, limit=1)
        self.assertEqual(selected, [])

    def test_allows_new_entry_after_upstream_replaces_audio(self):
        """Once Buzzsprout replaces the MP3 (new length & duration), filter selects it normally."""
        self._write_index(["Buzzsprout-20148830"])
        feed_entries = [
            self._make_entry("Buzzsprout-20217329", "JSX Buys Another Airline", "24005232", "1998"),
            self._make_entry("Buzzsprout-20148830", "Singapore's Brand and Network Struggles", "25460701", "2119"),
        ]
        with patch.object(rss, "DOCS_DATA_DIR", self.docs_data):
            selected = rss.filter_new_episodes(feed_entries, show=self.show, limit=1)
        self.assertEqual([e["id"] for e in selected], ["Buzzsprout-20217329"])

    def test_ignores_feed_wide_placeholder_enclosure_lengths(self):
        """Hosts emitting a constant dummy byte length across >=3 existing entries must not trigger."""
        self._write_index(["ep-1", "ep-2", "ep-3"])
        feed_entries = [
            self._make_entry("ep-4", "New Episode", "10000000", "2100"),
            self._make_entry("ep-3", "Old 3", "10000000", "2100"),
            self._make_entry("ep-2", "Old 2", "10000000", "2100"),
            self._make_entry("ep-1", "Old 1", "10000000", "2100"),
        ]
        with patch.object(rss, "DOCS_DATA_DIR", self.docs_data):
            selected = rss.filter_new_episodes(feed_entries, show=self.show, limit=1)
        self.assertEqual([e["id"] for e in selected], ["ep-4"])

    def test_allows_same_length_if_itunes_duration_differs_significantly(self):
        """If two entries somehow share byte size but differ in duration by >2s, allow processing."""
        self._write_index(["ep-1"])
        feed_entries = [
            self._make_entry("ep-2", "New Episode", "25460701", "1998"),
            self._make_entry("ep-1", "Old Episode", "25460701", "2119"),
        ]
        with patch.object(rss, "DOCS_DATA_DIR", self.docs_data):
            selected = rss.filter_new_episodes(feed_entries, show=self.show, limit=1)
        self.assertEqual([e["id"] for e in selected], ["ep-2"])


class TestTranscriptDuplicateGuard(unittest.TestCase):
    """Layer 1: Post-Channel-B / cache transcript 4-gram containment gate."""

    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="test_tx_dup_"))
        self.docs_data = self.tmp_dir / "docs" / "data"
        self.cache_dir = self.tmp_dir / ".cache" / "ch_b"
        self.show_dir = self.docs_data / "airshow"
        self.episodes_dir = self.show_dir / "episodes"
        self.episodes_dir.mkdir(parents=True, exist_ok=True)
        self.show = {
            "id": "airshow",
            "title": "The Air Show",
            "subtitle": "Aviation Business",
            "rss_url": "https://feeds.buzzsprout.com/2329718.rss",
        }
        self._seed_existing_episode("Buzzsprout-20148830", "Singapore's Brand and Network Struggles", _make_singapore_transcript())

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _seed_existing_episode(self, guid: str, title: str, transcript: list[dict]) -> None:
        ep_doc = {
            "schema_version": "3.0",
            "show_id": "airshow",
            "guid": guid,
            "title": title,
            "pub_date": "2026-11-19T11:00:00Z",
            "duration_sec": 2120,
            "audio_url": f"https://example.com/{guid}.mp3",
            "summary_zh": "摘要",
            "key_takeaways_zh": ["要点"],
            "highlights": [],
            "vocab_notes": [],
            "references": [],
            "transcript": transcript,
        }
        (self.episodes_dir / f"{guid}.json").write_text(json.dumps(ep_doc, ensure_ascii=False), encoding="utf-8")
        index_doc = {
            "schema_version": "3.0",
            "show_id": "airshow",
            "podcast_title": "The Air Show",
            "rss_url": self.show["rss_url"],
            "updated_at": "2026-11-19T12:00:00Z",
            "episodes": [
                {
                    "guid": guid,
                    "title": title,
                    "pub_date": "2026-11-19T11:00:00Z",
                    "duration_sec": 2120,
                    "audio_url": ep_doc["audio_url"],
                    "file": f"episodes/{guid}.json",
                    "summary_zh": "摘要",
                    "key_takeaways_zh": ["要点"],
                    "highlights_count": 0,
                    "transcript_count": len(ep_doc["transcript"]),
                }
            ],
        }
        (self.show_dir / "index.json").write_text(json.dumps(index_doc, ensure_ascii=False), encoding="utf-8")

    def test_detects_duplicate_and_allows_distinct_transcript(self):
        dup_tx = _make_singapore_transcript()
        distinct_tx = _make_jsx_transcript()
        with patch.object(storage, "DOCS_DATA_DIR", self.docs_data):
            match = storage.find_duplicate_transcript_episode("airshow", "Buzzsprout-20217329", dup_tx)
            self.assertIsNotNone(match)
            self.assertEqual(match["guid"], "Buzzsprout-20148830")
            self.assertGreaterEqual(match["containment"], 0.9)

            no_match = storage.find_duplicate_transcript_episode("airshow", "Buzzsprout-20217329", distinct_tx)
            self.assertIsNone(no_match)

    def test_runner_aborts_before_channel_a_and_cache_save_on_duplicate(self):
        entry = {
            "id": "Buzzsprout-20217329",
            "title": "JSX Buys Another Airline",
            "published": "2026-12-03T11:00:00Z",
            "enclosures": [{"href": "https://example.com/20217329.mp3", "type": "audio/mpeg"}],
        }
        args = types.SimpleNamespace(chunk_sec=300, dry_run=False, max_chunks=0, no_cache=False)
        dup_tx = _make_singapore_transcript()

        def fake_download(url, dest_path, show_id=""):
            dest_path.write_bytes(b"fake-mp3")
            return 8

        def fake_chunk(audio_path, output_dir, chunk_sec, show_id=""):
            chunk = output_dir / "chunk_000.mp3"
            chunk.write_bytes(b"fake-chunk")
            return [chunk]

        with (
            patch.object(storage, "DOCS_DATA_DIR", self.docs_data),
            patch.object(storage, "CH_B_CACHE_DIR", self.cache_dir),
            patch.object(runner, "DOCS_DATA_DIR", self.docs_data),
            patch.object(runner, "download_audio_file", side_effect=fake_download),
            patch.object(runner, "get_audio_duration_sec", return_value=2120),
            patch.object(runner, "chunk_audio", side_effect=fake_chunk),
            patch.object(runner, "run_channel_b", return_value=dup_tx),
            patch.object(runner, "run_channel_a") as mock_ch_a,
            patch.object(runner, "atomic_save_episode") as mock_save,
        ):
            with self.assertRaises(storage.DuplicateEpisodeContentError):
                runner.process_episode(entry, args, self.show, glossary_text="")

            mock_ch_a.assert_not_called()
            mock_save.assert_not_called()
            self.assertFalse(storage.get_ch_b_cache_path("airshow", "Buzzsprout-20217329").exists())

    def test_runner_clears_poisoned_cache_on_duplicate(self):
        entry = {
            "id": "Buzzsprout-20217329",
            "title": "JSX Buys Another Airline",
            "published": "2026-12-03T11:00:00Z",
            "enclosures": [{"href": "https://example.com/20217329.mp3", "type": "audio/mpeg"}],
        }
        args = types.SimpleNamespace(chunk_sec=300, dry_run=False, max_chunks=0, no_cache=False)
        dup_tx = _make_singapore_transcript()

        with (
            patch.object(storage, "DOCS_DATA_DIR", self.docs_data),
            patch.object(storage, "CH_B_CACHE_DIR", self.cache_dir),
            patch.object(runner, "DOCS_DATA_DIR", self.docs_data),
            patch.object(runner, "run_channel_a") as mock_ch_a,
        ):
            storage.save_ch_b_cache("airshow", "Buzzsprout-20217329", 300, 2120, "https://example.com/20217329.mp3", dup_tx)
            self.assertTrue(storage.get_ch_b_cache_path("airshow", "Buzzsprout-20217329").exists())

            with self.assertRaises(storage.DuplicateEpisodeContentError):
                runner.process_episode(entry, args, self.show, glossary_text="")

            mock_ch_a.assert_not_called()
            self.assertFalse(storage.get_ch_b_cache_path("airshow", "Buzzsprout-20217329").exists())


class TestValidateDataDuplicateTranscript(unittest.TestCase):
    """Layer 2: validate_data.py reports hard error when two episodes share duplicate transcripts."""

    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="test_val_dup_"))
        self.docs_data = self.tmp_dir / "docs" / "data"
        self.show_dir = self.docs_data / "airshow"
        self.episodes_dir = self.show_dir / "episodes"
        self.episodes_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _build_fixture(self, second_transcript: list[dict]) -> None:
        ep1_tx = _make_singapore_transcript()
        ep2_tx = second_transcript

        eps = [
            ("Buzzsprout-20217329", "JSX Buys Another Airline", "2026-12-03T11:00:00Z", ep2_tx),
            ("Buzzsprout-20148830", "Singapore's Brand and Network Struggles", "2026-11-19T11:00:00Z", ep1_tx),
        ]
        index_eps = []
        for guid, title, pub_date, tx in eps:
            ep_doc = {
                "schema_version": "3.0",
                "show_id": "airshow",
                "guid": guid,
                "title": title,
                "pub_date": pub_date,
                "duration_sec": 2120,
                "audio_url": f"https://example.com/{guid}.mp3",
                "summary_zh": "本期摘要内容。",
                "key_takeaways_zh": ["核心要点一"],
                "highlights": [
                    {
                        "start_sec": 20,
                        "title_zh": "高光",
                        "summary_zh": "高光摘要",
                        "quote_en": "Welcome back to The Air Show.",
                    }
                ],
                "vocab_notes": [],
                "references": [],
                "transcript": tx,
            }
            (self.episodes_dir / f"{guid}.json").write_text(json.dumps(ep_doc, ensure_ascii=False), encoding="utf-8")
            index_eps.append({
                "guid": guid,
                "title": title,
                "pub_date": pub_date,
                "duration_sec": 2120,
                "audio_url": ep_doc["audio_url"],
                "file": f"episodes/{guid}.json",
                "summary_zh": ep_doc["summary_zh"],
                "key_takeaways_zh": ep_doc["key_takeaways_zh"],
                "highlights_count": 1,
                "transcript_count": len(tx),
            })

        index_doc = {
            "schema_version": "3.0",
            "show_id": "airshow",
            "podcast_title": "The Air Show",
            "rss_url": "https://feeds.buzzsprout.com/2329718.rss",
            "updated_at": "2026-12-03T14:23:57Z",
            "episodes": index_eps,
        }
        (self.show_dir / "index.json").write_text(json.dumps(index_doc, ensure_ascii=False), encoding="utf-8")

    def test_validate_rejects_duplicate_transcripts(self):
        self._build_fixture(_make_singapore_transcript())
        reporter = validate_data.ValidationReporter(strict=True)
        with patch.object(validate_data, "DOCS_DATA_DIR", self.docs_data):
            validate_data.validate_show_catalog_and_episodes("airshow", None, reporter)
        self.assertTrue(any("Duplicate transcript content detected" in e for e in reporter.errors))

    def test_validate_passes_distinct_transcripts(self):
        self._build_fixture(_make_jsx_transcript())
        reporter = validate_data.ValidationReporter(strict=True)
        with patch.object(validate_data, "DOCS_DATA_DIR", self.docs_data):
            validate_data.validate_show_catalog_and_episodes("airshow", None, reporter)
        self.assertEqual(reporter.errors, [])


if __name__ == "__main__":
    unittest.main()
