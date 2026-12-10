"""Streaming analysis must retain windows that cross decoder block boundaries."""
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

import numpy as np

from kadrflow import analyze, utils


class StreamingAudioTest(unittest.TestCase):
    def setUp(self):
        self.audio = np.random.default_rng(42).uniform(-0.5, 0.5, 16000 * 31 + 731).astype(np.float32)

    def chunks(self, *args, **kwargs):
        # Deliberately not aligned with FFT hops or loudness windows.
        for start in range(0, len(self.audio), 7919):
            yield self.audio[start:start + 7919]

    def test_energy_matches_whole_audio(self):
        hop = 0.17
        size = int(hop * 16000)
        frames = self.audio[:len(self.audio) // size * size].reshape(-1, size)
        expected = 20 * np.log10(np.maximum(np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12), 1e-6))
        with mock.patch.object(utils, "iter_audio_mono", self.chunks):
            levels, average = analyze.energy_curve(Path("unused"), hop=hop)
        np.testing.assert_array_equal(levels, expected)
        self.assertEqual(average, float(np.mean(expected)))

    def test_reaction_features_keep_boundary_frames(self):
        expected = analyze._frame_features(self.audio)
        captured = []
        def capture(features, kind):
            captured.append(features)
            return []
        with mock.patch.object(utils, "iter_audio_mono", self.chunks), mock.patch.object(analyze, "_reaction_segments", capture):
            analyze.audio_reactions(Path("unused"))
        for key in ("rms", "flatness", "high_ratio", "zcr"):
            np.testing.assert_array_equal(captured[0][key], expected[key])

    def test_decoder_keeps_final_partial_block(self):
        pcm = (self.audio * 32767).astype("<i2")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audio.wav"
            with wave.open(str(path), "wb") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(16000)
                out.writeframes(pcm.tobytes())
            blocks = list(utils.iter_audio_mono(path))
            self.assertGreater(len(blocks), 1)
            self.assertLessEqual(max(map(len, blocks)), 30 * 16000)
            np.testing.assert_array_equal(np.concatenate(blocks), pcm.astype(np.float32) / 32768.0)
