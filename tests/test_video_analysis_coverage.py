"""Truthful bounded video extraction coverage, with synthetic local files/decoders only."""
import math
import unittest
from unittest.mock import Mock, patch
import cv2
import numpy as np
from backend import attachments as mod
from tests.test_attachments import make_mp4_with_text


class VideoCoverageTests(unittest.TestCase):
    def test_real_short_video_counts_decodes_and_labels_approx_times(self):
        raw = make_mp4_with_text("Synthetic coverage")
        with patch.object(mod, "_ocr_png_bytes", return_value="Synthetic coverage"), \
             patch.object(mod, "_transcode_to_wav", return_value=False):
            text = mod.extract_attachment("clip.mp4", raw)["content"]
        self.assertIn("Decoded 4 of 4 sample reads", text)
        self.assertIn("~0.2s", text)
        self.assertIn("~1.8s", text)
        self.assertIn("OCR completed on 4; text found on 4", text)
        self.assertIn("Audio coverage: audio track could not be decoded or was absent", text)
        self.assertEqual(text.count("Synthetic coverage"), 1)

    def sample(self, *, fps=10.0, decoded=True, peak=1.0, transcript=("test words", None), no_frames=False):
        frame = np.zeros((6, 10, 3), dtype=np.uint8)
        cap = Mock()
        readings = [(False,None),(True,frame),(False,None),(True,frame)]
        if no_frames: readings = [(False,None)] * 4
        positions = iter([3.0, 0.0])
        def prop(k):
            if k == cv2.CAP_PROP_POS_FRAMES:
                return next(positions)
            return {cv2.CAP_PROP_FRAME_COUNT:20,cv2.CAP_PROP_FRAME_WIDTH:10,
                    cv2.CAP_PROP_FRAME_HEIGHT:6,cv2.CAP_PROP_FPS:fps}.get(k,0)
        cap.get.side_effect = prop
        cap.read.side_effect = readings
        with patch.object(mod.cv2,"VideoCapture",return_value=cap), \
             patch.object(mod,"_transcode_to_wav",return_value=decoded), \
             patch.object(mod,"_wav_info",return_value={"duration":4.0,"peak":peak}), \
             patch.object(mod,"_transcribe_wav_file",return_value=transcript) as transcriber, \
             patch.object(mod,"_ocr_png_bytes",side_effect=[None,""]):
            text = mod._extract_video("fixture.mp4",b"synthetic", ".mp4",None)
        cap.release.assert_called_once()
        return text, transcriber.call_count

    def test_partial_sample_read_uses_reported_locations_not_targets(self):
        text, calls = self.sample()
        self.assertIn("Decoded 2 of 4 sample reads",text)
        self.assertIn("~0.2s, position unavailable",text)
        self.assertIn("OCR completed on 1; text found on 0",text)
        self.assertIn("Audio coverage: decoded 4.0s; transcribed",text)
        self.assertEqual(calls,1)

    def test_unknown_fps_actual_index_no_invented_time_and_silent_window(self):
        text, calls = self.sample(fps=math.nan,peak=0.0)
        self.assertIn("frame 2, position unavailable",text)
        self.assertNotIn("nan",text.lower())
        self.assertIn("no audible signal in the checked window; not transcribed",text)
        self.assertEqual(calls,0)

    def test_no_readable_samples_is_not_a_claim_of_no_onscreen_text(self):
        text, calls = self.sample(decoded=False,no_frames=True)
        self.assertIn("Decoded 0 of 4 sample reads",text)
        self.assertIn("no OCR result available",text)
        self.assertNotIn("none detected",text)
        self.assertEqual(calls,0)

    def test_nonready_or_empty_transcriber_never_claims_transcription(self):
        for result, expected in [((None,"Local transcription unavailable."),"transcription unavailable"),
                                 (("",None),"no speech detected by transcriber")]:
            with self.subTest(result=result):
                text, calls = self.sample(transcript=result)
                self.assertIn("Audio coverage: decoded 4.0s; "+expected,text)
                self.assertNotIn("full video analyzed",text.lower())
                self.assertEqual(calls,1)
