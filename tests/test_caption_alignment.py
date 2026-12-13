from __future__ import annotations

import unittest

from caption_alignment import align_spoken_words


class CaptionAlignmentTests(unittest.TestCase):
    def test_script_fallback_covers_spoken_hindi_words_across_segment(self) -> None:
        cues, timing_source = align_spoken_words("यह मेरा सपना है", 2.0, 6.0)

        self.assertEqual([cue["text"] for cue in cues], ["यह", "मेरा", "सपना", "है"])
        self.assertEqual(timing_source, "script-proportional")
        self.assertEqual(cues[0]["start"], 2.0)
        self.assertEqual(cues[-1]["end"], 6.0)
        self.assertTrue(all(left["end"] == right["start"] for left, right in zip(cues, cues[1:])))

    def test_edge_tts_word_boundaries_are_shifted_to_video_time(self) -> None:
        cues, timing_source = align_spoken_words(
            "नया सवेरा",
            4.0,
            6.0,
            [
                {"text": "नया", "start": 0.1, "end": 0.6, "timing_source": "edge-tts-word-boundary"},
                {"text": "सवेरा", "start": 0.7, "end": 1.5, "timing_source": "edge-tts-word-boundary"},
            ],
        )

        self.assertEqual(timing_source, "edge-tts-word-boundary")
        self.assertEqual(cues[0], {"start": 4.1, "end": 4.6, "text": "नया"})
        self.assertEqual(cues[1], {"start": 4.7, "end": 5.5, "text": "सवेरा"})

    def test_caption_text_always_comes_from_spoken_hindi_script(self) -> None:
        cues, timing_source = align_spoken_words(
            "यह मेरा सपना है",
            0.0,
            4.0,
            [
                {"text": "Never", "start": 0.0, "end": 0.4, "timing_source": "edge-tts-word-boundary"},
                {"text": "give", "start": 0.5, "end": 0.9, "timing_source": "edge-tts-word-boundary"},
                {"text": "up", "start": 1.0, "end": 1.4, "timing_source": "edge-tts-word-boundary"},
                {"text": "today", "start": 1.5, "end": 2.0, "timing_source": "edge-tts-word-boundary"},
            ],
        )

        self.assertEqual(timing_source, "edge-tts-word-boundary")
        self.assertEqual([cue["text"] for cue in cues], ["यह", "मेरा", "सपना", "है"])

    def test_empty_text_has_no_caption_cues(self) -> None:
        cues, timing_source = align_spoken_words("", 0.0, 2.0)

        self.assertEqual(cues, [])
        self.assertEqual(timing_source, "none")


if __name__ == "__main__":
    unittest.main()
