"""Unit tests for TAL broken audio URL detection, live archive resolution, and self-healing repair."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from pipeline import hooks_tal, runner, storage


class _FakeResp:
    def __init__(self, status_code=200, headers=None, content=b"", url=""):
        self.status_code = status_code
        self.headers = headers or {}
        self.content = content
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class TestTalAudioProbeAndSlug(unittest.TestCase):
    def test_slugify_tal_title(self):
        self.assertEqual(hooks_tal.slugify_tal_title("189: Hitler\u2019s Yacht"), "hitlers-yacht")
        self.assertEqual(hooks_tal.slugify_tal_title("903: The Big Blob of Compute"), "the-big-blob-of-compute")
        self.assertEqual(hooks_tal.slugify_tal_title("895: Label Maker!"), "label-maker")

    def test_is_audio_url_broken_and_healthy(self):
        self.assertTrue(hooks_tal.is_audio_url_broken(404, "text/html"))
        self.assertTrue(hooks_tal.is_audio_url_broken(410, ""))
        self.assertTrue(hooks_tal.is_audio_url_broken(200, "text/html"))
        # Transient errors / timeouts must NOT be misclassified as broken
        self.assertFalse(hooks_tal.is_audio_url_broken(None, ""))
        self.assertFalse(hooks_tal.is_audio_url_broken(500, "text/html"))
        self.assertFalse(hooks_tal.is_audio_url_broken(503, ""))
        self.assertFalse(hooks_tal.is_audio_url_broken(429, ""))
        self.assertFalse(hooks_tal.is_audio_url_broken(200, "audio/mpeg"))

        self.assertTrue(hooks_tal.is_audio_url_healthy(200, "audio/mpeg"))
        self.assertTrue(hooks_tal.is_audio_url_healthy(206, "audio/mpeg"))
        self.assertFalse(hooks_tal.is_audio_url_healthy(200, "text/html"))
        self.assertFalse(hooks_tal.is_audio_url_healthy(404, "text/html"))

    def test_probe_audio_url_status_falls_back_to_range_get_on_405(self):
        with mock.patch.object(
            hooks_tal.requests,
            "head",
            return_value=_FakeResp(405, {"Content-Type": "text/plain"}),
        ), mock.patch.object(
            hooks_tal.requests,
            "get",
            return_value=_FakeResp(206, {"Content-Type": "audio/mpeg; charset=binary"}),
        ) as mock_get:
            status, ctype = hooks_tal.probe_audio_url_status("https://example.com/903.mp3")
            self.assertEqual(status, 206)
            self.assertEqual(ctype, "audio/mpeg")
            self.assertEqual(mock_get.call_args.kwargs["headers"]["Range"], "bytes=0-0")

    def test_resolve_live_tal_archive_url_prefers_rss_then_transcript_then_slug(self):
        ep_meta = {
            "guid": "37484 at https://www.thisamericanlife.org",
            "title": "189: Hitler\u2019s Yacht",
            "audio_url": "https://www.thisamericanlife.org/sites/default/files/audio/189/OLDHASH/189.mp3",
        }
        # 1. RSS match wins without calling transcript resolver
        with mock.patch.object(
            hooks_tal,
            "fetch_tal_episode_page",
            return_value=("https://www.thisamericanlife.org/sites/default/files/audio/upload/archive/189.mp3", "", []),
        ) as mock_fetch, mock.patch.object(
            hooks_tal,
            "resolve_tal_episode_slug_from_transcript",
        ) as mock_tx:
            url = hooks_tal.resolve_live_tal_archive_url(
                ep_meta,
                rss_links_by_guid={ep_meta["guid"]: "https://www.thisamericanlife.org/189/hitlers-yacht"},
            )
            self.assertEqual(url, "https://www.thisamericanlife.org/sites/default/files/audio/upload/archive/189.mp3")
            mock_fetch.assert_called_once_with("https://www.thisamericanlife.org/189/hitlers-yacht", show_id="tal")
            mock_tx.assert_not_called()

        # 2. When RSS does not have the episode, transcript page resolver is used
        with mock.patch.object(
            hooks_tal,
            "resolve_tal_episode_slug_from_transcript",
            return_value="https://www.thisamericanlife.org/189/hitlers-yacht",
        ) as mock_tx, mock.patch.object(
            hooks_tal,
            "fetch_tal_episode_page",
            return_value=("https://www.thisamericanlife.org/sites/default/files/audio/upload/archive/189.mp3", "", []),
        ) as mock_fetch:
            url = hooks_tal.resolve_live_tal_archive_url(ep_meta, rss_links_by_guid={}, rss_links_by_ep_num={})
            self.assertEqual(url, "https://www.thisamericanlife.org/sites/default/files/audio/upload/archive/189.mp3")
            mock_tx.assert_called_once_with(189, show_id="tal")
            mock_fetch.assert_called_once_with("https://www.thisamericanlife.org/189/hitlers-yacht", show_id="tal")


class TestRepairTalBrokenAudioUrls(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.docs_dir = Path(self.tmp.name) / "docs" / "data"
        self.tal_dir = self.docs_dir / "tal"
        self.eps_dir = self.tal_dir / "episodes"
        self.eps_dir.mkdir(parents=True, exist_ok=True)

        self.show = {
            "id": "tal",
            "title": "This American Life",
            "subtitle": "Narrative Journalism",
            "rss_url": "https://www.thisamericanlife.org/podcast/rss.xml",
            "accent_color": "#2D6A4F",
            "scraper_hook": "tal",
            "enabled": True,
        }
        self.guid = "37484 at https://www.thisamericanlife.org"
        self.safe_guid = storage.make_safe_guid(self.guid)
        self.old_url = "https://www.thisamericanlife.org/sites/default/files/audio/189/OLD/189.mp3"
        self.new_url = "https://www.thisamericanlife.org/sites/default/files/audio/upload/archive/189.mp3"

        self.ep_file = self.eps_dir / f"{self.safe_guid}.json"
        self.ep_doc = {
            "schema_version": "3.0",
            "show_id": "tal",
            "guid": self.guid,
            "title": "189: Hitler\u2019s Yacht",
            "pub_date": "2026-12-07T01:00:00Z",
            "duration_sec": 3547,
            "audio_url": self.old_url,
            "summary_zh": "测试摘要",
            "key_takeaways_zh": ["要点一"],
            "highlights": [
                {"start_sec": 0, "title_zh": "序幕", "summary_zh": "摘要", "quote_en": "Quote 1"},
                {"start_sec": 197, "title_zh": "第一幕", "summary_zh": "摘要", "quote_en": "Quote 2"},
            ],
            "vocab_notes": [
                {"term": "war booty", "meaning_zh": "战利品", "note_zh": "说明", "start_sec": 314},
            ],
            "references": [
                {"title": "Ref 1", "category": "other", "context_zh": "说明", "start_sec": 3530, "links": []},
            ],
            "transcript": [
                {"start_sec": 0, "speaker": "Ira Glass", "en": "Hello welcome to the show.", "zh": "你好欢迎收听节目。"},
                {"start_sec": 197, "speaker": "Alix Spiegel", "en": "Act one begins right here.", "zh": "第一幕从这里开始。"},
                {"start_sec": 3536, "speaker": "Ira Glass", "en": "Thanks for listening tonight.", "zh": "感谢今晚收听。"},
            ],
        }
        self.ep_file.write_text(json.dumps(self.ep_doc, ensure_ascii=False, indent=2), encoding="utf-8")

        self.index_file = self.tal_dir / "index.json"
        self.index_doc = {
            "schema_version": "3.0",
            "show_id": "tal",
            "podcast_title": "This American Life",
            "rss_url": self.show["rss_url"],
            "updated_at": "2026-12-07T05:52:38Z",
            "episodes": [
                {
                    "guid": self.guid,
                    "title": self.ep_doc["title"],
                    "pub_date": self.ep_doc["pub_date"],
                    "duration_sec": 3547,
                    "audio_url": self.old_url,
                    "file": f"episodes/{self.safe_guid}.json",
                    "summary_zh": "测试摘要",
                    "key_takeaways_zh": ["要点一"],
                    "highlights_count": 2,
                    "transcript_count": 3,
                }
            ],
        }
        self.index_file.write_text(json.dumps(self.index_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def _patch_dirs(self):
        manifest_file = self.docs_dir / "shows.json"
        return (
            mock.patch.object(runner, "DOCS_DATA_DIR", self.docs_dir),
            mock.patch.object(storage, "DOCS_DATA_DIR", self.docs_dir),
            mock.patch.object(storage, "SHOWS_MANIFEST_FILE", manifest_file),
            mock.patch.object(storage, "load_podcasts_config", return_value={"site_title": "Test", "shows": [self.show]}),
        )

    def test_repairs_broken_404_episode_with_asr_realignment(self):
        def fake_probe(url, timeout=15):
            if url == self.old_url:
                return 404, "text/html"
            if url == self.new_url:
                return 200, "audio/mpeg"
            return 404, "text/html"

        def fake_download(url, dest_path, show_id=""):
            Path(dest_path).write_bytes(b"ID3fake")
            return 7

        def fake_realign(show_id, ep_data, local_audio, new_duration_sec):
            ep_data["transcript"][0]["start_sec"] = 0
            ep_data["transcript"][1]["start_sec"] = 185
            ep_data["transcript"][2]["start_sec"] = 3450
            ep_data["highlights"][1]["start_sec"] = 185
            ep_data["references"][0]["start_sec"] = 3440
            return True, {"anchors_per_100_words": 50.0, "median_shift": 12, "p90_shift": 80, "max_shift": 86}

        p1, p2, p3, p4 = self._patch_dirs()
        with p1, p2, p3, p4, \
             mock.patch.object(hooks_tal, "probe_audio_url_status", side_effect=fake_probe), \
             mock.patch.object(hooks_tal, "resolve_live_tal_archive_url", return_value=self.new_url), \
             mock.patch.object(runner, "download_audio_file", side_effect=fake_download), \
             mock.patch.object(runner, "get_audio_duration_sec", return_value=3468), \
             mock.patch.object(runner, "get_tal_asr_enabled", return_value=True), \
             mock.patch.object(runner, "_realign_episode_data_with_asr", side_effect=fake_realign) as mock_realign:
            repaired, broken, failed = runner.repair_tal_broken_audio_urls(
                self.show,
                feed_entries=[],
                dry_run=False,
            )

        self.assertEqual((repaired, broken, failed), (1, 1, 0))
        mock_realign.assert_called_once()

        saved_ep = json.loads(self.ep_file.read_text(encoding="utf-8"))
        saved_idx = json.loads(self.index_file.read_text(encoding="utf-8"))
        self.assertEqual(saved_ep["audio_url"], self.new_url)
        self.assertEqual(saved_ep["duration_sec"], 3468)
        self.assertEqual(saved_ep["transcript"][1]["start_sec"], 185)
        self.assertEqual(saved_ep["transcript"][2]["start_sec"], 3450)
        self.assertEqual(saved_idx["episodes"][0]["audio_url"], self.new_url)
        self.assertEqual(saved_idx["episodes"][0]["duration_sec"], 3468)

    def test_refuses_to_save_unaligned_when_duration_changes_significantly_and_asr_fails(self):
        def fake_probe(url, timeout=15):
            return (404, "text/html") if url == self.old_url else (200, "audio/mpeg")

        def fake_download(url, dest_path, show_id=""):
            Path(dest_path).write_bytes(b"ID3fake")
            return 7

        p1, p2, p3, p4 = self._patch_dirs()
        with p1, p2, p3, p4, \
             mock.patch.object(hooks_tal, "probe_audio_url_status", side_effect=fake_probe), \
             mock.patch.object(hooks_tal, "resolve_live_tal_archive_url", return_value=self.new_url), \
             mock.patch.object(runner, "download_audio_file", side_effect=fake_download), \
             mock.patch.object(runner, "get_audio_duration_sec", return_value=3468), \
             mock.patch.object(runner, "get_tal_asr_enabled", return_value=True), \
             mock.patch.object(runner, "_realign_episode_data_with_asr", return_value=(False, None)):
            repaired, broken, failed = runner.repair_tal_broken_audio_urls(
                self.show,
                feed_entries=[],
                dry_run=False,
            )

        self.assertEqual((repaired, broken, failed), (0, 1, 1))
        # Original files must remain untouched
        saved_ep = json.loads(self.ep_file.read_text(encoding="utf-8"))
        self.assertEqual(saved_ep["audio_url"], self.old_url)
        self.assertEqual(saved_ep["duration_sec"], 3547)

    def test_skips_transient_500_without_modifying_files(self):
        p1, p2, p3, p4 = self._patch_dirs()
        with p1, p2, p3, p4, \
             mock.patch.object(hooks_tal, "probe_audio_url_status", return_value=(500, "text/html")), \
             mock.patch.object(hooks_tal, "resolve_live_tal_archive_url") as mock_resolve:
            repaired, broken, failed = runner.repair_tal_broken_audio_urls(
                self.show,
                feed_entries=[],
                dry_run=False,
            )

        self.assertEqual((repaired, broken, failed), (0, 0, 0))
        mock_resolve.assert_not_called()

    def test_dry_run_does_not_download_or_write(self):
        def fake_probe(url, timeout=15):
            return (404, "text/html") if url == self.old_url else (200, "audio/mpeg")

        p1, p2, p3, p4 = self._patch_dirs()
        with p1, p2, p3, p4, \
             mock.patch.object(hooks_tal, "probe_audio_url_status", side_effect=fake_probe), \
             mock.patch.object(hooks_tal, "resolve_live_tal_archive_url", return_value=self.new_url), \
             mock.patch.object(runner, "download_audio_file") as mock_dl:
            repaired, broken, failed = runner.repair_tal_broken_audio_urls(
                self.show,
                feed_entries=[],
                dry_run=True,
            )

        self.assertEqual((repaired, broken, failed), (0, 1, 0))
        mock_dl.assert_not_called()
        saved_ep = json.loads(self.ep_file.read_text(encoding="utf-8"))
        self.assertEqual(saved_ep["audio_url"], self.old_url)


if __name__ == "__main__":
    unittest.main()
