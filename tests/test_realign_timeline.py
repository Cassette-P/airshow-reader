"""Unit tests for scripts/realign_timeline.py (zero-API timeline realignment)."""

from pathlib import Path
import random
import sys
import unittest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import realign_timeline as rt


def _make_story(n_sentences: int, seed: int = 7) -> list[str]:
    rng = random.Random(seed)
    vocab = [f"w{i}" for i in range(400)]
    return [" ".join(rng.choice(vocab) for _ in range(rng.randint(8, 16))) + "." for _ in range(n_sentences)]


class TestRealignCore(unittest.TestCase):
    def test_tokenize_normalizes_case_apostrophes_and_punctuation(self):
        self.assertEqual(rt.tokenize("Don\u2019t STOP -- 20% now."), ["don't", "stop", "20", "now"])

    def test_find_anchors_is_strictly_monotone(self):
        story = _make_story(60)
        ours = rt.tokenize(" ".join(story))
        refs = ["intro", "noise", "words"] + ours[:200] + ["adlib", "extra"] + ours[200:]
        anchors = rt.find_anchors(ours, refs)
        self.assertGreater(len(anchors), len(ours) * 0.8)
        for (o1, r1), (o2, r2) in zip(anchors, anchors[1:]):
            self.assertLess(o1, o2)
            self.assertLess(r1, r2)

    def test_compute_new_starts_recovers_true_times_from_drifted_input(self):
        story = _make_story(80)
        true_start = [i * 7 for i in range(len(story))]  # seconds, 7s per sentence
        # reference = per-word times with constant speech rate inside each sentence
        ref_tokens: list[str] = []
        ref_times: list[float] = []
        for sent, t0 in zip(story, true_start):
            toks = rt.tokenize(sent)
            for j, tok in enumerate(toks):
                ref_tokens.append(tok)
                ref_times.append(t0 + 6.0 * j / len(toks))
        # our transcript has "drifted" (early) timestamps, as produced by inline audio models
        transcript = [
            {"id": i + 1, "start_sec": max(0, t - (i % 5) * 4), "speaker": "A", "en": s, "zh": "x"}
            for i, (s, t) in enumerate(zip(story, true_start))
        ]
        new_starts, stats = rt.compute_new_starts(transcript, ref_tokens, ref_times, duration_sec=true_start[-1] + 10)
        self.assertGreater(stats["anchors_per_100_words"], 50)
        errs = [abs(n - t) for n, t in zip(new_starts, true_start)]
        self.assertLessEqual(max(errs), 1)
        self.assertEqual(new_starts, sorted(new_starts))

    def test_timed_paragraph_reference_caps_music_gaps(self):
        # 3-word paragraph followed by a 100s gap must not be stretched across the gap
        tokens, times = rt.reference_from_timed_paragraphs([(10.0, "one two three"), (110.0, "four five")], 130)
        self.assertEqual(tokens, ["one", "two", "three", "four", "five"])
        self.assertLess(times[2], 10.0 + 3 / rt.TAL_MAX_WORDS_PER_SEC_FLOOR)
        self.assertEqual(times[3], 110.0)

    def test_apply_new_timeline_remaps_side_fields_monotonically(self):
        ep = {
            "duration_sec": 100,
            "transcript": [
                {"id": 1, "start_sec": 0},
                {"id": 2, "start_sec": 20},
                {"id": 3, "start_sec": 40},
                {"id": 4, "start_sec": 60},
            ],
            "highlights": [{"start_sec": 20}, {"start_sec": 60}],
            "vocab_notes": [{"start_sec": 30}],
            "references": [{"start_sec": 40}, {"start_sec": None}],
        }
        rt.apply_new_timeline(ep, [0, 25, 48, 66])
        self.assertEqual([s["start_sec"] for s in ep["transcript"]], [0, 25, 48, 66])
        self.assertEqual([h["start_sec"] for h in ep["highlights"]], [25, 66])  # exact knots
        self.assertEqual(ep["vocab_notes"][0]["start_sec"], 36)  # midpoint of 25..48 -> 36.5 -> 36/37
        self.assertEqual(ep["references"][0]["start_sec"], 48)
        self.assertIsNone(ep["references"][1]["start_sec"])

    def test_mapper_clamps_to_duration(self):
        mapper = rt.make_time_mapper([0, 50], [0, 60], duration_sec=70)
        self.assertEqual(mapper(100), 70)
        self.assertEqual(mapper(0), 0)


if __name__ == "__main__":
    unittest.main()
