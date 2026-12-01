import json
import runpy
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image


DEMO = Path(__file__).resolve().parents[1] / "examples" / "offline_motion_demo.py"


class OfflineMotionDemo(unittest.TestCase):
    def test_demo_uses_local_pixels_and_real_tools(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "motion output"
            with (
                patch("sys.argv", [str(DEMO), "--out", str(output)]),
                patch.object(socket.socket, "connect", side_effect=AssertionError("network access")),
                patch.object(socket.socket, "connect_ex", side_effect=AssertionError("network access")),
            ):
                runpy.run_path(str(DEMO), run_name="__main__")

            def read_json(name):
                return json.loads((output / name).read_text(encoding="utf-8"))

            alpha = read_json("alpha/measurements.json")
            self.assertEqual(alpha["size"], [128, 32])
            self.assertEqual(alpha["partial_pixels"], 32)
            self.assertEqual(alpha["opaque_pixels"], 256)
            self.assertGreater(alpha["transparent_pixels"], 0)
            with Image.open(output / "assembly/frame_000.png") as frame:
                self.assertEqual(frame.getpixel((4, 20)), (241, 127, 63, 128))

            assembly = read_json("assembly/assembly.json")
            self.assertEqual(assembly["gif"]["durations_ms"], [80, 120, 80, 160])
            self.assertEqual(assembly["gif"]["decoded_total_ms"], 440)
            review = read_json("review/diagnostics.json")
            self.assertEqual(review["visual_acceptance"], "not_assessed")
            sequence, = review["sequences"]
            self.assertEqual(sequence["playback_semantics"], "loop")
            self.assertEqual(sequence["identical_pixel_frame_pairs"], [{"first": 1, "second": 3}])
            self.assertEqual(sequence["total_duration_ms"], 440)
            page = (output / "review/index.html").read_text(encoding="utf-8")
            self.assertIn("data:image/png;base64,", page)
            self.assertNotIn("<script src=", page)
