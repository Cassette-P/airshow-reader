"""Unit tests for TAL Transcript-First Mode (tal_transcript.py & agent_prep.py)."""

import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import agent_prep
from pipeline import tal_transcript as tt


class TestTalTranscriptParserAndSplitter(unittest.TestCase):
    def test_clean_stage_directions_strips_uppercase_tags_and_keeps_bleep(self):
        self.assertEqual(tt.clean_tal_stage_directions("[MUSIC PLAYING]"), "")
        self.assertEqual(tt.clean_tal_stage_directions("[LAUGHTER] Hello there! [CLEARS THROAT]"), "Hello there!")
        self.assertEqual(tt.clean_tal_stage_directions("What the [BLEEP] happened [he] asked?"), "What the [bleep] happened [he] asked?")

    def test_is_tal_promo_segment_matches_ads_only_not_credits(self):
        self.assertTrue(tt.is_tal_promo_segment("Join This American Life Partners at thisamericanlife.org/lifepartners."))
        self.assertTrue(tt.is_tal_promo_segment("Support for This American Life comes from Squarespace."))
        self.assertFalse(tt.is_tal_promo_segment("Our website, thisamericanlife.org. I'm Ira Glass."))
        self.assertFalse(tt.is_tal_promo_segment("From WBEZ Chicago, it's This American Life."))

    def test_split_sentences_protects_abbreviations_and_quotes(self):
        text = 'Dr. Smith went to the U.S. Capitol. "Wait," Mr. Jones said. Did he return? Yes!'
        sents = tt.split_sentences(text)
        self.assertEqual(
            sents,
            [
                "Dr. Smith went to the U.S. Capitol.",
                '"Wait," Mr. Jones said.',
                "Did he return?",
                "Yes!",
            ],
        )

    def test_split_long_paragraph_respects_word_budget(self):
        s1 = "First sentence has plenty of spoken details about the town in Minnesota and how everyone remembered it differently."
        s2 = "Second sentence adds more narrative tension when the reporter walks down the main street looking for the old plaque."
        s3 = "Third sentence explains why the museum curator paused before answering the question about the 1862 archive."
        s4 = "Fourth sentence wraps up the scene with a quiet observation from the local historian."
        para = " ".join([s1, s2, s3, s4])
        blocks = tt.split_long_paragraph(para, max_words=55)
        self.assertGreaterEqual(len(blocks), 2)
        for b in blocks:
            self.assertLessEqual(len(b.split()), 60)
        self.assertEqual(" ".join(blocks), para)

    def test_parse_html_preserves_role_speaker_when_host_div_omits_h4(self):
        html = b"""
        <html><body>
          <div class="act">
            <h3>Act One: What You Don't Know</h3>
            <div class="act-inner">
              <div class="host">
                <h4>Lulu Wang</h4>
                <p begin="00:05:10.00">[MUSIC PLAYING] We arrived in Changchun in the winter.</p>
              </div>
              <div class="subject">
                <h4>Little Nainai</h4>
                <p begin="00:05:40.00">[SPEAKING CHINESE]</p>
              </div>
              <div class="host">
                <p begin="00:05:58.72">That's me asking Little Nainai if that is really a joke.</p>
              </div>
              <div class="subject">
                <h4>Devon</h4>
                <p begin="00:06:15.00">[LAUGHS] It really was!</p>
              </div>
            </div>
          </div>
        </body></html>
        """
        paras = tt.parse_tal_transcript_html(html)
        # [SPEAKING CHINESE] alone should be dropped; host div without h4 must inherit Lulu Wang (not Little Nainai)
        self.assertEqual(len(paras), 3)
        self.assertEqual(paras[0]["speaker"], "Lulu Wang")
        self.assertEqual(paras[0]["text"], "We arrived in Changchun in the winter.")
        self.assertEqual(paras[1]["speaker"], "Lulu Wang")
        self.assertAlmostEqual(paras[1]["begin_sec"], 358.72, places=2)
        self.assertEqual(paras[2]["speaker"], "Devon")
        self.assertEqual(paras[2]["text"], "It really was!")

    def test_infer_speaker_name_hints_only_maps_unambiguous_first_names(self):
        show_notes = (
            "Prologue: Devon Taylor recounts her shift in Memphis. "
            "Act One: John Biewen talks with John Smith about history."
        )
        hints = tt.infer_speaker_name_hints(["Ira Glass", "Devon", "John", "Guest"], show_notes=show_notes)
        # Devon uniquely matches Devon Taylor; John is ambiguous (John Biewen vs John Smith) and must NOT be mapped
        self.assertEqual(hints, [("Devon", "Devon Taylor")])

    def test_build_tal_translate_batches_covers_all_ids_in_order(self):
        segs = [{"id": i, "start_sec": i * 5, "speaker": "Ira Glass", "en": "word " * 30} for i in range(1, 201)]
        batches = tt.build_tal_translate_batches(segs, target_words_per_batch=2000, max_batches=5)
        self.assertEqual(len(batches), 3)
        flat_ids = [item["id"] for b in batches for item in b]
        self.assertEqual(flat_ids, list(range(1, 201)))

    def test_translate_system_prompt_contains_no_transliteration_redline(self):
        prompt = tt.build_tal_translate_system_prompt(
            show_title="This American Life",
            show_subtitle="Narrative Journalism",
            glossary_text="Ira Glass",
            speaker_hints=[("Henry", "Henry Zhang")],
        )
        self.assertIn("CRITICAL REDLINE #1", prompt)
        self.assertIn("NEVER TRANSLITERATE ENGLISH PERSON NAMES", prompt)
        self.assertIn("Henry -> Henry Zhang", prompt)

    def test_get_entry_pub_date_supports_plain_dict_from_archive_scraper(self):
        from pipeline.rss import get_entry_pub_date

        self.assertEqual(
            get_entry_pub_date({"published": "2018-08-10T00:00:00Z"}),
            "2018-08-10T00:00:00Z",
        )

    @patch("agent_prep.requests.get")
    def test_scrape_tal_archive_prefers_radio_air_date_over_cms_published_time(self, mock_get):
        html = (
            b'<html><head><link rel="shortlink" href="https://www.thisamericanlife.org/node/43997" />'
            b'<meta property="article:published_time" content="2018-08-03T11:33:01-04:00" /></head>'
            b'<body><header><h1>The Feather Heist</h1>'
            b'<div class="field-name-field-radio-air-date"><span class="date-display-single">August 10, 2018</span></div>'
            b'</header></body></html>'
        )
        mock_get.return_value = MagicMock(
            status_code=200,
            url="https://www.thisamericanlife.org/654/the-feather-heist",
            content=html,
        )
        entry = agent_prep.scrape_tal_archive_entry_by_number(654)
        self.assertEqual(entry["published"], "2018-08-10T00:00:00Z")


class TestAgentPrepTalTranscriptFirst(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="test_tal_tx_first_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    @patch("agent_prep.requests.get")
    def test_fetch_tal_transcript_html_fails_loudly_on_404(self, mock_get):
        mock_get.return_value = MagicMock(status_code=404, content=b"Not Found")
        with self.assertRaises(RuntimeError) as ctx:
            agent_prep.fetch_tal_transcript_html(999)
        self.assertIn("not available yet", str(ctx.exception))

    def test_merge_tal_batches_stitches_zh_and_speaker_and_rejects_missing_ids(self):
        work_dir = self.tmp / "tal__ep-896"
        batches_dir = work_dir / "batches"
        out_dir = work_dir / "batches_out"
        batches_dir.mkdir(parents=True)
        out_dir.mkdir(parents=True)

        base_segs = [
            {"id": 1, "start_sec": 12, "speaker": "Ira Glass", "en": "Hello everyone.", "act": "Prologue"},
            {"id": 2, "start_sec": 20, "speaker": "Devon", "en": "I worked in Memphis.", "act": "Prologue"},
            {"id": 3, "start_sec": 35, "speaker": "Ira Glass", "en": "Back next week.", "act": "Act One"},
        ]
        seg_path = work_dir / "tal_segments.json"
        seg_path.write_text(json.dumps(base_segs), encoding="utf-8")

        b0_in = batches_dir / "batch_000.json"
        b1_in = batches_dir / "batch_001.json"
        b0_out = out_dir / "batch_000.json"
        b1_out = out_dir / "batch_001.json"

        b0_in.write_text(json.dumps({"batch_index": 0, "items": base_segs[:2]}), encoding="utf-8")
        b1_in.write_text(json.dumps({"batch_index": 1, "items": base_segs[2:]}), encoding="utf-8")

        manifest = {
            "schema_version": "2.0",
            "mode": "tal_transcript_first",
            "show_id": "tal",
            "show_title": "This American Life",
            "guid": "46218 at https://www.thisamericanlife.org",
            "safe_guid": "46218_at_https_www.thisamericanlife.org",
            "title": "896: I Know What You Need",
            "pub_date": "2026-08-31T00:00:00Z",
            "duration_sec": 100,
            "audio_url": "https://example.com/896.mp3",
            "chunk_sec": 0,
            "timeline_aligned": True,
            "timeline_source": "asr",
            "tal_segments_path": str(seg_path),
            "ch_a_user_prompt_path": str(work_dir / "ch_a_user_prompt.txt"),
            "batches": [
                {"index": 0, "name": "batch_000.json", "input_json_path": str(b0_in), "output_json_path": str(b0_out)},
                {"index": 1, "name": "batch_001.json", "input_json_path": str(b1_in), "output_json_path": str(b1_out)},
            ],
        }
        (work_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        # 1. Missing id=2 should trigger deterministic hard failure
        b0_out.write_text(json.dumps({"items": [{"id": 1, "speaker": "Ira Glass", "zh": "大家好。"}]}), encoding="utf-8")
        b1_out.write_text(json.dumps({"items": [{"id": 3, "speaker": "Ira Glass", "zh": "下周见。"}]}), encoding="utf-8")
        with self.assertRaises(ValueError) as ctx:
            agent_prep.merge_tal_batches(work_dir)
        self.assertIn("missing 1 id(s)", str(ctx.exception))

        # 2. Complete valid output stitches zh & upgrades 'Devon' -> 'Devon Taylor' while preserving start_sec & en
        b0_out.write_text(
            json.dumps({
                "items": [
                    {"id": 1, "speaker": "Ira Glass", "zh": "大家好。"},
                    {"id": 2, "speaker": "Ms. Devon Taylor", "zh": "我在孟菲斯打过工。"},
                ]
            }),
            encoding="utf-8",
        )
        fake_cache = self.tmp / "ch_b_cache"
        with patch("pipeline.storage.CH_B_CACHE_DIR", fake_cache):
            merged = agent_prep.merge_tal_batches(work_dir)

        self.assertEqual(len(merged), 3)
        self.assertEqual(merged[1]["speaker"], "Devon Taylor")
        self.assertEqual(merged[1]["start_sec"], 20)
        self.assertEqual(merged[1]["en"], "I worked in Memphis.")
        self.assertEqual(merged[1]["zh"], "我在孟菲斯打过工。")
        ch_a_prompt = (work_dir / "ch_a_user_prompt.txt").read_text(encoding="utf-8")
        self.assertIn("[00:20] Devon Taylor: I worked in Memphis.", ch_a_prompt)

    def test_finalize_preserves_precalibrated_tal_asr_timeline(self):
        work_dir = self.tmp / "tal__ep-896"
        work_dir.mkdir(parents=True)
        ch_a_path = work_dir / "ch_a.json"
        ch_a_path.write_text(
            json.dumps({
                "summary_zh": "这是一期关于善意与错位的深度叙事特稿摘要。" * 8,
                "key_takeaways_zh": ["Prologue：引子", "Act One：第一幕", "Act Two：第二幕"],
                "highlights": [
                    {"start_sec": 12, "title_zh": "Prologue: 引子", "summary_zh": "开场故事。", "quote_en": "Hello everyone."},
                    {"start_sec": 20, "title_zh": "Act One: 孟菲斯", "summary_zh": "回忆打工。", "quote_en": "I worked in Memphis."},
                    {"start_sec": 35, "title_zh": "Act Two: 尾声", "summary_zh": "收束全文。", "quote_en": "Back next week."},
                    {"start_sec": 40, "title_zh": "彩蛋", "summary_zh": "结语。", "quote_en": "Back next week."},
                ],
                "vocab_notes": [],
                "references": [],
            }),
            encoding="utf-8",
        )
        manifest = {
            "schema_version": "2.0",
            "mode": "tal_transcript_first",
            "show_id": "tal",
            "show_title": "This American Life",
            "guid": "46218 at https://www.thisamericanlife.org",
            "safe_guid": "46218_at_https_www.thisamericanlife.org",
            "title": "896: I Know What You Need",
            "pub_date": "2026-08-31T00:00:00Z",
            "duration_sec": 100,
            "audio_url": "https://example.com/896.mp3",
            "chunk_sec": 0,
            "show_notes": "",
            "timeline_aligned": True,
            "timeline_source": "asr",
            "ch_a_output_path": str(ch_a_path),
        }
        (work_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        cached = {
            "transcript": [
                {"id": 1, "start_sec": 12, "speaker": "Ira Glass", "en": "Hello everyone.", "zh": "大家好。"},
            ]
        }
        config = {"shows": [{"id": "tal", "title": "This American Life", "scraper_hook": "tal"}]}

        with (
            patch("agent_prep.load_ch_b_cache", return_value=cached),
            patch("agent_prep.atomic_save_episode") as mock_save,
            patch("agent_prep.delete_ch_b_cache"),
            patch("agent_prep.realign_saved_episode") as mock_realign,
        ):
            agent_prep.finalize_episode(
                work_dir=work_dir,
                config=config,
                skip_links=True,
                skip_validate=True,
                realign=True,
            )
        mock_save.assert_called_once()
        mock_realign.assert_not_called()


class TestCloudTalTranscriptFirstPipeline(unittest.TestCase):
    """Test cloud process.py TAL Transcript-First, wait-for-transcript deferral, ASR calibration, and pure-text translation."""

    def setUp(self):
        from pipeline.gemini import reset_ch_b_quota_state

        reset_ch_b_quota_state()

    def tearDown(self):
        from pipeline.gemini import reset_ch_b_quota_state

        reset_ch_b_quota_state()

    def test_build_tal_translate_batch_user_prompt_carries_readonly_prev_context(self):
        items = [{"id": 10, "speaker": "Ira Glass", "en": "And then he left."}]
        p0 = tt.build_tal_translate_batch_user_prompt(
            items,
            batch_index=0,
            total_batches=3,
            prev_context_items=[{"speaker": "Ira Glass", "en": "Ignored", "zh": "忽略"}],
        )
        self.assertNotIn("Previous Batch Context", p0)

        prev = [
            {"speaker": "Ira Glass", "en": f"Prev line {i}", "zh": f"前文第{i}句"}
            for i in range(1, 7)
        ]
        p1 = tt.build_tal_translate_batch_user_prompt(
            items,
            batch_index=1,
            total_batches=3,
            prev_context_items=prev,
        )
        self.assertIn("Previous Batch Context (READ-ONLY", p1)
        self.assertNotIn("Prev line 1", p1)  # only last 5 kept
        self.assertIn("Prev line 2", p1)
        self.assertIn("前文第6句", p1)
        self.assertIn('"id": 10', p1)

    @patch("time.sleep")
    def test_run_channel_b_tal_translate_free_to_paid_overflow_and_context(self, mock_sleep):
        from pipeline.gemini import run_channel_b_tal_translate

        # 6 segments across 2 batches (target_words_per_batch=15)
        segs = [
            {"id": i, "start_sec": i * 10, "speaker": "Devon" if i == 2 else "Ira Glass", "en": f"Sentence number {i} with enough words here."}
            for i in range(1, 7)
        ]

        free_prompts: list[str] = []
        free_models: list[str] = []
        paid_prompts: list[str] = []

        b0_json = json.dumps({
            "items": [
                {"id": 1, "speaker": "Ira Glass", "zh": "第一句。"},
                {"id": 2, "speaker": "Devon Taylor", "zh": "第二句。"},
                {"id": 3, "speaker": "Ira Glass", "zh": "第三句。"},
            ]
        })
        b1_json = json.dumps({
            "items": [
                {"id": 4, "speaker": "Ira Glass", "zh": "第四句。"},
                {"id": 5, "speaker": "Ira Glass", "zh": "第五句。"},
                {"id": 6, "speaker": "Ira Glass", "zh": "第六句。"},
            ]
        })

        def free_stream(**kw):
            free_prompts.append(kw["contents"][0])
            free_models.append(kw["model"])
            if len(free_prompts) == 1:
                return [MagicMock(text=b0_json)]
            raise Exception("429 RESOURCE_EXHAUSTED: GenerateRequestsPerDayPerProjectPerModel-FreeTier")

        def paid_stream(**kw):
            paid_prompts.append(kw["contents"][0])
            return [MagicMock(text=b1_json)]

        free_client = MagicMock()
        free_client.models.generate_content_stream.side_effect = free_stream
        paid_client = MagicMock()
        paid_client.models.generate_content_stream.side_effect = paid_stream

        def fake_factory(api_key=None):
            return free_client if api_key == "free_key" else paid_client

        with patch.dict(
            "os.environ",
            {
                "GEMINI_API_KEY": "paid_key",
                "GEMINI_API_KEY_CH_B": "free_key",
                "CH_B_FREE_RPM": "0",
                "CH_B_FREE_RPD": "20",
                "CH_B_FREE_OVERFLOW_TO_PAID": "true",
                "CHUNK_SLEEP_SEC": "0",
            },
            clear=True,
        ), patch("pipeline.gemini.create_genai_client", side_effect=fake_factory):
            result = run_channel_b_tal_translate(
                segments=segs,
                glossary_text="",
                duration_sec=100,
                show_notes="Devon Taylor tells her story.",
                show_title="This American Life",
                target_words_per_batch=15,
                max_batches=2,
            )

        self.assertEqual(len(result), 6)
        # Zero audio File API uploads ever made
        free_client.files.upload.assert_not_called()
        paid_client.files.upload.assert_not_called()
        # Batch 0 succeeded on Hydrogen Free; Batch 1 cascaded Hydrogen -> Helium Free before overflowing to Paid
        self.assertEqual(free_models, ["gemini-4-hydrogen", "gemini-4-hydrogen", "gemini-helium"])
        # Speaker normalization & exact timestamp/en preservation
        self.assertEqual(result[1]["speaker"], "Devon Taylor")
        self.assertEqual(result[1]["start_sec"], 20)
        self.assertEqual(result[1]["zh"], "第二句。")
        # Batch 1 carried Batch 0's EN + ZH context into Free cascade attempts and Paid overflow
        self.assertEqual(free_prompts[1], paid_prompts[0])
        self.assertEqual(free_prompts[2], paid_prompts[0])
        self.assertIn("Previous Batch Context", paid_prompts[0])
        self.assertIn("第三句。", paid_prompts[0])

    @patch("time.sleep")
    def test_run_channel_b_tal_translate_free_cascade_hydrogen_to_helium_without_paid(self, mock_sleep):
        from pipeline.gemini import run_channel_b_tal_translate

        segs = [
            {"id": i, "start_sec": i * 10, "speaker": "Ira Glass", "en": f"Sentence number {i} with enough words here."}
            for i in range(1, 7)
        ]
        free_models: list[str] = []
        b0_json = json.dumps({"items": [{"id": i, "speaker": "Ira Glass", "zh": f"第{i}句。"} for i in (1, 2, 3)]})
        b1_json = json.dumps({"items": [{"id": i, "speaker": "Ira Glass", "zh": f"第{i}句。"} for i in (4, 5, 6)]})

        def free_stream(**kw):
            model = kw["model"]
            free_models.append(model)
            if len(free_models) == 1:
                return [MagicMock(text=b0_json)]
            if model == "gemini-4-hydrogen":
                raise Exception("429 RESOURCE_EXHAUSTED: GenerateRequestsPerDayPerProjectPerModel-FreeTier")
            return [MagicMock(text=b1_json)]

        free_client = MagicMock()
        free_client.models.generate_content_stream.side_effect = free_stream
        paid_client = MagicMock()

        def fake_factory(api_key=None):
            return free_client if api_key == "free_key" else paid_client

        with patch.dict(
            "os.environ",
            {
                "GEMINI_API_KEY": "paid_key",
                "GEMINI_API_KEY_CH_B": "free_key",
                "CH_B_FREE_RPM": "0",
                "CH_B_FREE_RPD": "20",
                "CH_B_FREE_OVERFLOW_TO_PAID": "true",
                "CHUNK_SLEEP_SEC": "0",
            },
            clear=True,
        ), patch("pipeline.gemini.create_genai_client", side_effect=fake_factory):
            result = run_channel_b_tal_translate(
                segments=segs,
                glossary_text="",
                duration_sec=100,
                show_title="This American Life",
                target_words_per_batch=15,
                max_batches=2,
            )

        self.assertEqual(len(result), 6)
        self.assertEqual(free_models, ["gemini-4-hydrogen", "gemini-4-hydrogen", "gemini-helium"])
        paid_client.models.generate_content_stream.assert_not_called()

    @patch("pipeline.runner.atomic_save_episode")
    @patch("pipeline.runner.resolve_references_links", return_value=[])
    @patch("pipeline.runner.run_channel_a")
    @patch("pipeline.runner.run_channel_b_tal_translate")
    @patch("pipeline.runner.align_tal_segments_with_asr")
    @patch("pipeline.runner.run_channel_b")
    @patch("pipeline.runner.chunk_audio")
    @patch("pipeline.runner.get_audio_duration_sec", return_value=3600)
    @patch("pipeline.runner.download_audio_file")
    @patch("pipeline.runner.fetch_tal_transcript_html_optional")
    @patch("pipeline.hooks_tal.hook_tal_preprocess")
    def test_process_episode_tal_transcript_first_with_cloud_asr(
        self,
        mock_tal_hook,
        mock_fetch_html,
        mock_dl,
        mock_dur,
        mock_chunk,
        mock_ch_b_audio,
        mock_asr,
        mock_tal_translate,
        mock_ch_a,
        mock_links,
        mock_save,
    ):
        import argparse
        from pipeline.runner import process_episode

        mock_tal_hook.return_value = {
            "audio_url": "https://www.thisamericanlife.org/sites/default/files/audio/upload/archive/905.mp3",
            "show_notes": "### Prologue\nBy: Ira Glass",
            "speaker_roster": ["Ira Glass"],
            "parsed_acts": [{"label": "Prologue", "title": "", "reporters": ["Ira Glass"], "body": ""}],
            "episode_number": 905,
        }
        mock_fetch_html.return_value = (
            b'<html><body><div class="act"><h3>Prologue</h3><div class="act-inner">'
            b'<div class="host"><h4>Ira Glass</h4><p begin="00:00:10.00">Welcome to the show.</p></div>'
            b'</div></div></body></html>'
        )
        mock_asr.return_value = (True, "asr", {"segments": 1})
        mock_tal_translate.return_value = [
            {"id": 1, "start_sec": 10, "speaker": "Ira Glass", "en": "Welcome to the show.", "zh": "欢迎收听节目。"}
        ]
        mock_ch_a.return_value = {
            "summary_zh": "摘要",
            "key_takeaways_zh": ["要点"],
            "highlights": [],
            "vocab_notes": [],
            "references": [],
        }

        entry = {
            "id": "99999 at https://www.thisamericanlife.org",
            "guid": "99999 at https://www.thisamericanlife.org",
            "title": "905: Official Transcript Ready",
            "published": "2026-12-13T00:00:00Z",
            "enclosures": [{"href": "https://example.com/905.mp3"}],
        }
        show = {"id": "tal", "title": "This American Life", "subtitle": "Narrative", "scraper_hook": "tal", "content_style": "narrative"}
        args = argparse.Namespace(chunk_sec=300, max_chunks=0, dry_run=False, no_cache=True)

        with patch("pipeline.runner.find_duplicate_transcript_episode", return_value=None), \
             patch("pipeline.runner.save_ch_b_cache"), \
             patch("pipeline.runner.delete_ch_b_cache"):
            status = process_episode(entry, args, show, glossary_text="")

        self.assertIsNone(status)
        mock_asr.assert_called_once()
        mock_tal_translate.assert_called_once()
        mock_chunk.assert_not_called()
        mock_ch_b_audio.assert_not_called()
        mock_save.assert_called_once()

    @patch("pipeline.runner.download_audio_file")
    @patch("pipeline.runner.fetch_tal_transcript_html_optional", return_value=None)
    @patch("pipeline.hooks_tal.hook_tal_preprocess")
    def test_process_episode_tal_defers_fresh_episode_when_transcript_unpublished(
        self, mock_tal_hook, mock_fetch_html, mock_dl
    ):
        import argparse
        from datetime import datetime, timedelta, timezone
        from pipeline.runner import process_episode

        fresh_pub = (datetime.now(timezone.utc) - timedelta(hours=18)).strftime("%Y-%m-%dT%H:%M:%SZ")
        mock_tal_hook.return_value = {
            "audio_url": "https://example.com/906.mp3",
            "show_notes": "Notes",
            "speaker_roster": [],
            "parsed_acts": [],
            "episode_number": 906,
        }
        entry = {
            "id": "99998 at https://www.thisamericanlife.org",
            "guid": "99998 at https://www.thisamericanlife.org",
            "title": "906: Brand New Episode",
            "published": fresh_pub,
            "enclosures": [{"href": "https://example.com/906.mp3"}],
        }
        show = {"id": "tal", "title": "This American Life", "subtitle": "Narrative", "scraper_hook": "tal", "content_style": "narrative"}
        args = argparse.Namespace(chunk_sec=300, max_chunks=0, dry_run=False, no_cache=True)

        with patch.dict("os.environ", {"TAL_TRANSCRIPT_WAIT_DAYS": "4"}, clear=False):
            status = process_episode(entry, args, show, glossary_text="")

        self.assertEqual(status, "deferred")
        mock_dl.assert_not_called()

    @patch("pipeline.runner.atomic_save_episode")
    @patch("pipeline.runner.resolve_references_links", return_value=[])
    @patch("pipeline.runner.run_channel_a")
    @patch("pipeline.runner.run_channel_b")
    @patch("pipeline.runner.chunk_audio")
    @patch("pipeline.runner.get_audio_duration_sec", return_value=300)
    @patch("pipeline.runner.download_audio_file")
    @patch("pipeline.runner.fetch_tal_transcript_html_optional", return_value=None)
    @patch("pipeline.hooks_tal.hook_tal_preprocess")
    def test_process_episode_tal_falls_back_to_audio_after_wait_window_expires(
        self,
        mock_tal_hook,
        mock_fetch_html,
        mock_dl,
        mock_dur,
        mock_chunk,
        mock_ch_b_audio,
        mock_ch_a,
        mock_links,
        mock_save,
    ):
        import argparse
        from datetime import datetime, timedelta, timezone
        from pipeline.runner import process_episode

        old_pub = (datetime.now(timezone.utc) - timedelta(days=6)).strftime("%Y-%m-%dT%H:%M:%SZ")
        mock_tal_hook.return_value = {
            "audio_url": "https://example.com/907.mp3",
            "show_notes": "Notes",
            "speaker_roster": [],
            "parsed_acts": [],
            "episode_number": 907,
        }
        fake_chunk = MagicMock(spec=Path)
        fake_chunk.name = "chunk_000.mp3"
        fake_chunk.stat.return_value.st_size = 1024
        mock_chunk.return_value = [fake_chunk]
        mock_ch_b_audio.return_value = [
            {"id": 1, "start_sec": 0, "speaker": "Ira Glass", "en": "Fallback line.", "zh": "回退台词。"}
        ]
        mock_ch_a.return_value = {
            "summary_zh": "摘要",
            "key_takeaways_zh": ["要点"],
            "highlights": [],
            "vocab_notes": [],
            "references": [],
        }

        entry = {
            "id": "99997 at https://www.thisamericanlife.org",
            "guid": "99997 at https://www.thisamericanlife.org",
            "title": "907: Older Episode Without Transcript",
            "published": old_pub,
            "enclosures": [{"href": "https://example.com/907.mp3"}],
        }
        show = {"id": "tal", "title": "This American Life", "subtitle": "Narrative", "scraper_hook": "tal", "content_style": "narrative"}
        args = argparse.Namespace(chunk_sec=300, max_chunks=0, dry_run=False, no_cache=True)

        with patch.dict("os.environ", {"TAL_TRANSCRIPT_WAIT_DAYS": "4"}, clear=False), \
             patch("pipeline.runner.find_duplicate_transcript_episode", return_value=None), \
             patch("pipeline.runner.save_ch_b_cache"), \
             patch("pipeline.runner.delete_ch_b_cache"):
            status = process_episode(entry, args, show, glossary_text="")

        self.assertIsNone(status)
        mock_chunk.assert_called_once()
        mock_ch_b_audio.assert_called_once()
        mock_save.assert_called_once()

    def test_resolve_asr_python_falls_back_to_current_interpreter_when_faster_whisper_installed(self):
        import realign_timeline

        fake_root = Path(tempfile.mkdtemp(prefix="test_asr_root_"))
        try:
            with patch.object(realign_timeline, "PROJECT_ROOT", fake_root), \
                 patch.dict("os.environ", {"ASR_PYTHON": ""}, clear=False), \
                 patch("realign_timeline.importlib.util.find_spec", return_value=object()):
                resolved = realign_timeline.resolve_asr_python()
                self.assertEqual(resolved, Path(sys.executable))
        finally:
            shutil.rmtree(fake_root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
