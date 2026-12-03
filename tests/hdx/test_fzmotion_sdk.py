"""Fixed SDK wire fixtures, independent of the decoder's serializer."""

from pathlib import Path
import sys
import unittest


from modules.mocap.fzmotion import decode_frame


# Vendor proto tags: FrameId=1, TimeStamp=2, markers=3,
# camera sync=6, broadcast=7. Marker: Id=1, Name=2, XYZ=3/4/5.
MARKER = bytes.fromhex("0807 120462616c6c 1d0000a03f 25000020c0 2d00007040")
FRAME = bytes.fromhex(
    "082a 10e807 1a17 0807 120462616c6c 1d0000a03f 25000020c0 2d00007040 "
    "1a11 082a 1d00000000 250000003f 2d000080bf 309003 38f403"
)


class SDKDecoderTests(unittest.TestCase):
    def test_preserves_independent_markers_and_all_source_clocks(self):
        frame = decode_frame(FRAME)
        self.assertEqual(frame["frame_number"], 42)
        self.assertEqual(frame["source_timestamp"], 1000)
        self.assertEqual(frame["camera_sync_timestamp"], 400)
        self.assertEqual(frame["broadcast_timestamp"], 500)
        self.assertEqual(frame["markers"], [
            {"id": 7, "name": "ball", "x": 1.25, "y": -2.5, "z": 3.75},
            {"id": 42, "name": "", "x": 0.0, "y": 0.5, "z": -1.0},
        ])

    def test_empty_marker_frame_does_not_reuse_previous_coordinates(self):
        decode_frame(FRAME)
        self.assertEqual(decode_frame(bytes.fromhex("082b 1001"))["markers"], [])

    def test_rigid_body_and_marker_set_are_not_independent_markers(self):
        frame = decode_frame(bytes.fromhex("0801 22020809 42040a027365"))
        self.assertEqual(frame["markers"], [])
        self.assertEqual(frame["rigid_body_count"], 1)
        self.assertEqual(frame["marker_sets"], 1)

    def test_rejects_malformed_nonfinite_duplicate_and_nonframe_messages(self):
        duplicate = FRAME + bytes.fromhex("1a17") + MARKER
        nan = FRAME.replace(bytes.fromhex("1d0000a03f"), bytes.fromhex("1d0000c07f"))
        for packet in (b"", b"\xff", FRAME[:-1], duplicate, nan, bytes.fromhex("980601")):
            with self.subTest(packet=packet):
                with self.assertRaises(ValueError):
                    decode_frame(packet)


if __name__ == "__main__":
    unittest.main()
