import json
import tempfile
import unittest
from pathlib import Path

from segmentation_engine.episode_pipeline import (
    build_approved_timeline,
    build_event_candidates,
    initial_review,
)


class EpisodePipelineTests(unittest.TestCase):
    def test_candidates_cover_duration_and_keep_suggestions_reversible(self):
        candidates = build_event_candidates(
            duration=100,
            transcript=[{"start": 4, "end": 18, "text": "Find the captain and collect the reward"}],
            motion_events=[{"start": 50, "end": 58, "max_motion_score": 48}],
            audio_events=[{"start": 52, "end": 59, "max_audio_score": 900}],
            guide={"steps": ["Find the captain and collect the mission reward"]},
            window_seconds=45,
        )
        self.assertEqual([(c["source_range"]["start"], c["source_range"]["end"]) for c in candidates], [(0.0, 45.0), (45.0, 90.0), (90.0, 100.0)])
        self.assertIn("progression", candidates[0]["labels"])
        self.assertIn("action", candidates[1]["labels"])
        review = initial_review(candidates, "key")
        self.assertTrue(all(item["status"] == "unreviewed" for item in review["decisions"].values()))
        self.assertEqual(review["episode_timeline"], [])

    def test_only_kept_items_enter_timeline_and_shorts(self):
        candidates = build_event_candidates(100, [], [], [], {"steps": []}, 45)
        review = initial_review(candidates, "key")
        review["decisions"]["event_0000"].update({"status": "keep", "trim_start": 5, "trim_end": 20, "short_worthy": True})
        review["decisions"]["event_0001"].update({"status": "reject", "short_worthy": True})
        review["episode_timeline"] = ["event_0001", "event_0000"]
        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            (run / "data").mkdir()
            (run / "data" / "event_candidates.json").write_text(json.dumps(candidates), encoding="utf-8")
            (run / "data" / "review_decisions.json").write_text(json.dumps(review), encoding="utf-8")
            timeline, shorts = build_approved_timeline(run)
        self.assertEqual([item["candidate_id"] for item in timeline], ["event_0000"])
        self.assertEqual((timeline[0]["start"], timeline[0]["end"]), (5.0, 20.0))
        self.assertEqual([item["candidate_id"] for item in shorts], ["event_0000"])


if __name__ == "__main__":
    unittest.main()
