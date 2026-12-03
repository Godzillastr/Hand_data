"""Real-file regression checks for offline fmdata to replay-session conversion."""
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest

import numpy as np

from modules.common.paths import ROOT
from modules.common.recordings import load_mocap
from modules.mocap.fmdata import Reader, split_blocks, FormatError
from modules.mocap.geometry import skeleton_world


SOURCE = ROOT / "workflow/data/Data 2026-11-27 20-58-07.fmdata"


class FmdataSessionTests(unittest.TestCase):
    def converter(self):
        spec = importlib.util.find_spec("modules.mocap.fmdata_session")
        self.assertIsNotNone(spec, "fmdata session converter is not implemented")
        from modules.mocap.fmdata_session import convert_fmdata
        return convert_fmdata

    def sample(self, directory, frame_indices=(0, 1)):
        if not SOURCE.is_file():
            self.skipTest("Supplied Motar rigid/hand recording is absent")
        data = SOURCE.read_bytes()
        blocks = split_blocks(data)
        h = Reader(data[4:4 + blocks[0][1]])
        for _ in range(6):
            h.string()
        h.skip(9)
        frame_count, = h.unpack("<I")
        frames = blocks[-frame_count-1:-1]
        prefix = bytearray(data[:frames[0][0]])
        struct.pack_into("<I", prefix, 4 + h.pos - 4, len(frame_indices))
        offsets = []
        for number, index in enumerate(frame_indices, 1):
            offset, size = frames[index]
            frame = bytearray(data[offset:offset + 4 + size])
            struct.pack_into("<I", frame, 4, number)
            offsets.append(len(prefix))
            prefix.extend(frame)
        footer = struct.pack("<" + "Q" * len(offsets) + "I", *offsets, len(offsets))
        prefix.extend(struct.pack("<I", len(footer)) + footer)
        path = directory / "sample.fmdata"
        path.write_bytes(prefix)
        return path

    def test_preserves_assets_clocks_and_replays_without_devices(self):
        convert = self.converter()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = self.sample(root)
            output = root / "session"
            convert(source, output)
            records = [json.loads(line) for line in (output / "mocap_raw.jsonl").read_text().splitlines()]
            self.assertEqual(len(records), 2)
            self.assertEqual(records[0]["received_monotonic_ns"], 0)
            delta = records[1]["data"]["source_timestamp"] - records[0]["data"]["source_timestamp"]
            self.assertEqual(records[1]["received_monotonic_ns"], delta * 1000)
            data = records[0]["data"]
            self.assertEqual(len(data["independent_markers"]), 3)
            self.assertEqual(len(data["rigid_bodies"]), 1)
            body = data["rigid_bodies"][0]
            self.assertEqual(body["name"], "Rigid")
            np.testing.assert_allclose([body[k] for k in "xyz"], [319.2870483, 15.9260836, 25.9002228])
            hand, = data["custom_skeletons"]
            self.assertEqual((hand["name"], hand["type"], len(hand["bones"])), ("RightHandSys1", 1, 22))
            self.assertEqual(hand["bones"][17]["parent_id"], 0)
            self.assertEqual(hand["bones"][18]["parent_id"], 17)
            self.assertEqual(hand["bones"][8]["source_confidence"], 0)
            self.assertEqual(hand["bones"][8]["confidence"], 1)
            self.assertEqual(hand["bones"][1]["confidence"], 0)  # no thumb marker: keep hidden
            poses = skeleton_world(hand, "local")
            self.assertIn(18, poses)  # verified transform through structural joint 17
            self.assertNotIn(17, poses)  # structural joint is not an observed marker
            markers = {m["id"]: m for m in data["markers"]}
            np.testing.assert_allclose(poses[8][0], [markers[60113][k] for k in "xyz"], atol=0.001)
            recording = load_mocap(output)
            self.assertEqual(len(recording.frames), 2)
            self.assertEqual(recording.metadata["skeleton_space"], "local")
            self.assertEqual(recording.metadata["coordinate_unit"], "mm")
            self.assertEqual(len(recording.frames[0].markers), 25)
            self.assertFalse((output / "glove_raw.jsonl").exists())
            self.assertFalse((output / "mocap_packets.bin").exists())

    def test_refuses_overwrite(self):
        convert = self.converter()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = self.sample(root)
            output = root / "existing"
            output.mkdir()
            sentinel = output / "metadata.json"
            sentinel.write_text("keep")
            with self.assertRaises(FileExistsError):
                convert(source, output)
            self.assertEqual(sentinel.read_text(), "keep")

    def test_rejects_unknown_frame_tail_and_leaves_no_output(self):
        convert = self.converter()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = self.sample(root)
            data = bytearray(source.read_bytes())
            offset, size = split_blocks(data)[-2]
            data[offset + size + 3] = 1
            source.write_bytes(data)
            output = root / "session"
            with self.assertRaises(FormatError):
                convert(source, output)
            self.assertFalse(output.exists())

    def test_rejects_corrupt_frame_index(self):
        convert = self.converter()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = self.sample(root)
            data = bytearray(source.read_bytes())
            offset, _ = split_blocks(data)[-1]
            struct.pack_into("<Q", data, offset + 4, 1)
            source.write_bytes(data)
            with self.assertRaises(FormatError):
                convert(source, root / "session")

    def test_rejects_out_of_range_camera_observation_index(self):
        convert = self.converter()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = self.sample(root)
            data = bytearray(source.read_bytes())
            offset, size = split_blocks(data)[13]
            reader = Reader(bytes(data[offset + 4:offset + 4 + size]))
            reader.skip(50 + 20)
            reader.string()
            reader.skip(8)  # auxiliary value and observation count
            reader.string()
            struct.pack_into("<I", data, offset + 4 + reader.pos, 0xffffffff)
            source.write_bytes(data)
            with self.assertRaises(FormatError):
                convert(source, root / "session")

    def test_preserves_observation_missing_from_later_frame(self):
        convert = self.converter()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            # Frame numbers are patched, source timestamps and observations are preserved.
            # Pick an actual missing-marker frame rather than invent its replacement.
            from modules.mocap.fmdata_session import read_fmdata
            full = read_fmdata(SOURCE)
            index = next(i for i, f in enumerate(full.frames) if len(f["custom_skeletons"][0]["observed_markers"]) == 18)
            source = self.sample(root, (0, index))
            convert(source, root / "session")
            records = [json.loads(s) for s in (root / "session/mocap_raw.jsonl").read_text().splitlines()]
            self.assertEqual(len(records[0]["data"]["custom_skeletons"][0]["observed_markers"]), 19)
            self.assertEqual(len(records[1]["data"]["custom_skeletons"][0]["observed_markers"]), 18)


if __name__ == "__main__":
    unittest.main()
