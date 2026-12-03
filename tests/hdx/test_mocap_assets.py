"""SDK assets through real decode, persistence and offline playback."""
import argparse
import asyncio
import copy
import contextlib
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from modules.common import capture, recordings
from modules.mocap.fzmotion import decode_frame, frame_type


def sdk_frame():
    frame = frame_type()()
    frame.FrameId, frame.TimeStamp = 12, 345
    rigid = frame.rigidBodys.add(Id=8, Name="tool", X=100, Y=20, Z=30,
                                qw=1, IsTrack=True, QualityGrade=3)
    rigid.speeds.XfSpeed = 2.5
    hand = frame.customSkeleton.add(Id=4, Name="LeftHand", Type=1)
    hand.customSkeletonBones.add(Id=0, Name="LeftHand", ParentId=-1,
                                 X=10, Y=20, Z=30, qz=0.70710678,
                                 qw=0.70710678, Confidence=1)
    hand.customSkeletonBones.add(Id=1, Name="Thumb1", ParentId=0,
                                 X=2, Y=0, Z=0, qw=1, Confidence=0.75,
                                 AngleX=15, AngleY=-2, AngleZ=0)
    skeleton = frame.skeletons.add(Id=3, Name="body", IsTrack=True)
    skeleton.handMortorAngle["thumb"] = 0.5
    skeleton.skeletonBones.add(Id=0, ParentId=-1, qw=1, Confidence=1)
    group = frame.markerSet.add(Name="group")
    group.markers.add(Id=22, X=1, Y=2, Z=3)
    return frame


def hand_data():
    # Literal fixture independent of decoder and FK code.
    return {"id": 4, "name": "LeftHand", "type": 1, "bones": [
        {"id": 0, "name": "LeftHand", "parent_id": -1, "x": 10., "y": 20., "z": 30.,
         "qx": 0., "qy": 0., "qz": 2**-0.5, "qw": 2**-0.5, "confidence": 1.,
         "angle_x": 0., "angle_y": 0., "angle_z": 0.},
        {"id": 1, "name": "Thumb1", "parent_id": 0, "x": 2., "y": 0., "z": 0.,
         "qx": 0., "qy": 0., "qz": 0., "qw": 1., "confidence": 0.75,
         "angle_x": 15., "angle_y": -2., "angle_z": 0.},
    ]}


def assets():
    return {"frame_number": 12, "markers": [], "custom_skeletons": [hand_data()],
            "rigid_bodies": [{"id": 8, "name": "tool", "x": 100., "y": 20., "z": 30.,
                              "qx": 0., "qy": 0., "qz": 0., "qw": 1.,
                              "is_tracked": True, "quality_grade": 3}]}


def arguments(**options):
    values = dict(demo=False, coordinate_unit="unknown", up_axis="Y", skeleton_space="local",
                  mocap_only=True, glove_only=False, max_delta_ms=30, print_hz=1,
                  data_timeout=5, duration=0.025)
    values.update(options)
    return argparse.Namespace(**values)


class AssetDecodeTests(unittest.TestCase):
    def test_preserves_rigid_pose_hand_hierarchy_angles_and_other_sdk_assets(self):
        data = decode_frame(sdk_frame().SerializeToString())
        rigid = data.get("rigid_bodies", [{}])[0]
        self.assertEqual(rigid.get("name"), "tool")
        self.assertEqual((rigid["x"], rigid["qw"], rigid["is_tracked"], rigid["quality_grade"]),
                         (100, 1, True, 3))
        self.assertEqual(rigid["speeds"]["XfSpeed"], 2.5)
        hand = data["custom_skeletons"][0]
        self.assertEqual((hand["id"], hand["type"], hand["name"]), (4, 1, "LeftHand"))
        self.assertEqual(hand["bones"][0]["parent_id"], -1)
        self.assertEqual(hand["bones"][1]["confidence"], 0.75)
        self.assertEqual(hand["bones"][1]["angle_x"], 15)
        self.assertEqual(data["skeletons"][0]["hand_motor_angles"], {"thumb": 0.5})
        self.assertEqual(data["marker_set_data"][0]["markers"][0]["id"], 22)
        self.assertEqual(data["markers"], [])

    def test_rejects_nonfinite_asset_values_and_duplicate_joint_ids(self):
        for kind in ("rigid", "angle", "duplicate", "rigid_id"):
            frame = sdk_frame()
            if kind == "rigid":
                frame.rigidBodys[0].qx = float("nan")
            elif kind == "angle":
                frame.customSkeleton[0].customSkeletonBones[1].AngleX = float("inf")
            elif kind == "duplicate":
                frame.customSkeleton[0].customSkeletonBones[1].Id = 0
            else:
                frame.rigidBodys.add().CopyFrom(frame.rigidBodys[0])
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                decode_frame(frame.SerializeToString())


class AssetCaptureTests(unittest.TestCase):
    def test_demo_has_all_asset_types_and_22_joint_hand_without_devices(self):
        with tempfile.TemporaryDirectory() as temp:
            args = arguments(demo=True)
            recorder = capture.Recorder(Path(temp) / "session", args)
            receiver = capture.Capture(args, recorder)

            async def first_frame():
                source = asyncio.create_task(receiver.demo_source("mocap", 100))
                try:
                    return await asyncio.wait_for(receiver.queue.get(), 1)
                finally:
                    receiver.stop.set()
                    await source

            try:
                data = asyncio.run(first_frame()).data
                self.assertEqual(len(data.get("rigid_bodies", [])), 1)
                self.assertEqual(len(data["custom_skeletons"][0]["bones"]), 22)
                self.assertEqual(len(data["markers"]), 5)
            finally:
                recorder.close()

    def test_raw_packets_and_paired_jsonl_preserve_assets_without_scatter(self):
        with tempfile.TemporaryDirectory() as temp:
            recorder = capture.Recorder(Path(temp) / "session", arguments())
            try:
                packet = sdk_frame().SerializeToString()
                recorder.packet(packet, (111, 222))
                mocap = capture.make_sample("mocap", 1, decode_frame(packet), (111, 222))
                glove = capture.make_sample("glove", 1, {"adc": [4] * 45}, (111, 222))
                recorder.raw(mocap)
                pairer = capture.Pairer(30)
                pairer.add(mocap)
                pairer.add(glove)
                recorder.pair(pairer.ready(222, flush=True)[0])
                recorder.flush()
                blob = (recorder.directory / "mocap_packets.bin").read_bytes()
                self.assertEqual(struct.unpack("<QQI", blob[:20]), (111, 222, len(packet)))
                self.assertEqual(blob[20:], packet)
                pair = json.loads((recorder.directory / "paired.jsonl").read_text())
                self.assertEqual(pair["mocap"]["data"]["custom_skeletons"][0]["bones"][1]["angle_x"], 15)
                self.assertEqual(recorder.counts["paired_with_assets"], 1)
                self.assertEqual(recorder.counts["mocap_with_hands"], 1)
                self.assertEqual(recorder.metadata["skeleton_space"], "local")
            finally:
                recorder.close()

    def test_mocap_and_combined_accept_rigid_only_or_hand_only_frames(self):
        for combined in (False, True):
            for kind in ("rigid_bodies", "custom_skeletons"):
                with self.subTest(combined=combined, kind=kind), tempfile.TemporaryDirectory() as temp:
                    data = assets()
                    data["custom_skeletons" if kind == "rigid_bodies" else "rigid_bodies"] = []
                    args = arguments(mocap_only=not combined)
                    recorder = capture.Recorder(Path(temp) / "session", args)

                    async def mocap(receiver):
                        receiver.emit(capture.make_sample("mocap", 1, data, (1, 1000)))

                    async def glove(receiver):
                        receiver.emit(capture.make_sample("glove", 1, {"adc": [4] * 45}, (1, 1000)))

                    with patch.object(capture.Capture, "mocap", mocap), patch.object(capture.Capture, "glove", glove):
                        asyncio.run(capture.run(args, recorder))
                    self.assertTrue(recorder.metadata["capture_ok"])


class AssetTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_sdk_socket_saves_original_packets_before_filtering(self):
        import zmq
        import zmq.asyncio
        with tempfile.TemporaryDirectory() as temp:
            context = zmq.asyncio.Context()
            publisher = context.socket(zmq.XPUB)
            publisher.setsockopt(zmq.LINGER, 0)
            args = arguments(mocap_host="127.0.0.1", connect_timeout=1,
                             sdk_port=publisher.bind_to_random_port("tcp://127.0.0.1"))
            recorder = capture.Recorder(Path(temp) / "session", args)
            receiver = capture.Capture(args, recorder)
            task = asyncio.create_task(receiver.mocap())
            packet = sdk_frame().SerializeToString()
            packets = [b"\xff", packet, packet, bytes.fromhex("080d")]
            try:
                await asyncio.wait_for(publisher.recv(), 2)
                for payload in packets:
                    await publisher.send(payload)
                first = await asyncio.wait_for(receiver.queue.get(), 2)
                second = await asyncio.wait_for(receiver.queue.get(), 2)
                recorder.raw(first)
                recorder.raw(second)
                recorder.flush()
                recording = recordings.load_mocap(recorder.directory)
                self.assertEqual(recording.frames[0].custom_skeletons[0]["bones"][1]["angle_y"], -2)
                self.assertEqual(recording.frames[0].rigid_bodies[0]["quality_grade"], 3)
                self.assertEqual(recording.frames[1].custom_skeletons, ())
                self.assertEqual(receiver.mocap_duplicate_frames, 1)
                self.assertEqual(receiver.protocol_errors, 1)
                blob = (recorder.directory / "mocap_packets.bin").read_bytes()
                originals, offset = [], 0
                while offset < len(blob):
                    unix_ns, monotonic_ns, length = struct.unpack_from("<QQI", blob, offset)
                    self.assertGreater(unix_ns, 0)
                    self.assertGreater(monotonic_ns, 0)
                    offset += 20
                    originals.append(blob[offset:offset + length])
                    offset += length
                self.assertEqual(originals, packets)
            finally:
                receiver.stop.set()
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                recorder.close()
                publisher.close()
                context.term()


class AssetGeometryTests(unittest.TestCase):
    def test_world_positions_survive_zero_orientation_but_local_chain_does_not(self):
        from modules.mocap.geometry import skeleton_world
        hand = hand_data()
        hand["bones"][0]["qz"] = hand["bones"][0]["qw"] = 0
        np.testing.assert_allclose(skeleton_world(hand, "world")[0][0], [10, 20, 30])
        self.assertEqual(skeleton_world(hand, "local"), {})

    def test_local_parent_rotation_and_world_mode_have_different_literal_positions(self):
        from modules.mocap.geometry import skeleton_world
        local = skeleton_world(hand_data(), "local")
        np.testing.assert_allclose(local[1][0], [10, 22, 30], atol=1e-7)
        np.testing.assert_allclose(local[1][1] @ [1, 0, 0], [0, 1, 0], atol=1e-7)
        world = skeleton_world(hand_data(), "world")
        np.testing.assert_allclose(world[1][0], [2, 0, 0])

    def test_confidence_missing_parent_cycles_and_invalid_rotation_do_not_create_positions(self):
        from modules.mocap.geometry import skeleton_world
        hand = hand_data()
        hand["bones"][0]["confidence"] = 0
        self.assertEqual(skeleton_world(hand, "local"), {})
        self.assertEqual(set(skeleton_world(hand, "world")), {1})
        hand = hand_data()
        hand["bones"][1]["parent_id"] = 99
        self.assertEqual(set(skeleton_world(hand, "local")), {0})
        hand = hand_data()
        hand["bones"][0]["parent_id"] = 1
        self.assertEqual(skeleton_world(hand, "local"), {})
        hand = hand_data()
        hand["bones"][0]["qz"] = hand["bones"][0]["qw"] = 0
        self.assertEqual(skeleton_world(hand, "local"), {})


class AssetReplayTests(unittest.TestCase):
    def write_session(self, directory, space="local"):
        first, empty = assets(), {"frame_number": 13, "markers": []}
        rows = [{"received_monotonic_ns": t, "data": data}
                for t, data in ((1_000_000_000, first), (2_000_000_000, empty))]
        (directory / "mocap_raw.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        pairs = [{"glove": {"received_monotonic_ns": r["received_monotonic_ns"], "data": {"adc": [4] * 45}},
                  "matched": True, "delta_ms": 0, "mocap": r} for r in rows]
        pairs.append({"glove": {"received_monotonic_ns": 3_000_000_000, "data": {"adc": [9] * 45}},
                      "matched": False, "delta_ms": None, "mocap": rows[0]})
        (directory / "paired.jsonl").write_text("".join(json.dumps(r) + "\n" for r in pairs))
        (directory / "metadata.json").write_text(json.dumps({"skeleton_space": space, "up_axis": "Y"}))

    def test_raw_and_paired_load_assets_include_them_in_limits_and_clear_unmatched(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.write_session(directory)
            for loader in (recordings.load_mocap, recordings.load_recording):
                data = loader(directory)
                self.assertEqual(data.frames[0].rigid_bodies[0]["id"], 8)
                self.assertEqual(data.frames[0].custom_skeletons[0]["bones"][1]["angle_x"], 15)
                low, high = data.limits
                self.assertTrue(np.all(low <= [10, 22, 30]))
                self.assertTrue(np.all(high >= [100, 20, 30]))
                self.assertEqual(data.frames[-1].custom_skeletons, ())
                self.assertEqual(data.frames[-1].rigid_bodies, ())

    def test_replay_draws_hand_links_rigid_axes_and_clears_them_on_next_frame(self):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from modules.visualization.replay import ReplayWindows
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.write_session(directory)
            for view, loader in (("mocap", recordings.load_mocap), ("combined", recordings.load_recording)):
                windows = ReplayWindows(plt, loader(directory), view=view)
                try:
                    # One hand bone + three RGB axes, no scatter markers in fixture.
                    self.assertGreaterEqual(len(windows.axes3d.lines), 4)
                    self.assertIn("1 只灵巧手", windows.mocap_status.get_text())
                    lines = [np.asarray(line.get_data_3d()) for line in windows.axes3d.lines]
                    self.assertTrue(any(np.allclose(line, [[10, 10], [20, 22], [30, 30]]) for line in lines))
                    windows.clock.seek(1)
                    windows.refresh()
                    self.assertEqual(len(windows.axes3d.lines), 0)
                    self.assertEqual(len(windows.axes3d.collections), 0)
                finally:
                    windows.close()

    def test_unknown_mode_does_not_guess_and_override_renders_local_hand(self):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from modules.visualization.replay import ReplayWindows
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.write_session(directory, "unknown")
            data = recordings.load_mocap(directory)
            windows = ReplayWindows(plt, data, view="mocap")
            try:
                self.assertIn("--skeleton-space", windows.mocap_status.get_text())
                self.assertEqual(len(windows.axes3d.lines), 3)  # rigid only
            finally:
                windows.close()
            windows = ReplayWindows(plt, data, view="mocap", skeleton_space="local")
            try:
                self.assertGreaterEqual(len(windows.axes3d.lines), 4)
                self.assertGreaterEqual(windows.axes3d.get_ylim()[1], 22)
            finally:
                windows.close()

    def test_malformed_joint_is_reported_with_line_number(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.write_session(directory)
            path = directory / "mocap_raw.jsonl"
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            rows[0]["data"]["custom_skeletons"][0]["bones"][1]["x"] = float("nan")
            path.write_text("".join(json.dumps(r) + "\n" for r in rows))
            with self.assertRaisesRegex(ValueError, "第 1 行"):
                recordings.load_mocap(directory)

    def test_both_hands_can_reuse_joint_ids_and_hidden_nodes_are_not_linked(self):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from modules.visualization.replay import ReplayWindows
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.write_session(directory)
            data = recordings.load_mocap(directory)
            right = copy.deepcopy(data.frames[0].custom_skeletons[0])
            right["id"], right["name"] = 5, "RightHand"
            right["bones"][0]["x"] = 60
            data.frames[0].custom_skeletons += (right,)
            windows = ReplayWindows(plt, data, view="mocap", skeleton_space="local")
            try:
                self.assertEqual(len(windows.axes3d.lines), 5)
                self.assertIn("2 只灵巧手", windows.mocap_status.get_text())
                data.frames[0].custom_skeletons[0]["bones"][1]["confidence"] = 0
                windows._shown_index = -1
                windows._last_state = None
                windows.refresh()
                self.assertEqual(len(windows.axes3d.lines), 4)
            finally:
                windows.close()

    def test_mocap_and_combined_png_export_is_offline_and_preserves_source(self):
        from modules.visualization import replay
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.write_session(directory, "unknown")
            original = {p.name: p.read_bytes() for p in directory.iterdir()}
            for view in ("mocap", "combined"):
                output = directory / view
                with patch.dict("sys.modules", {"bleak": None, "zmq": None, "google.protobuf": None}):
                    result = replay.main(["--input", str(directory), "--skeleton-space", "local",
                                          "--save-preview", str(output)], view=view)
                self.assertEqual(result, 0)
                self.assertTrue((output / "mocap.png").read_bytes().startswith(b"\x89PNG"))
                if view == "combined":
                    self.assertTrue((output / "tactile.png").is_file())
            self.assertEqual({name: (directory / name).read_bytes() for name in original}, original)

    def test_combined_without_tactile_replays_saved_mocap_and_explains_missing_pairs(self):
        from modules.visualization import replay
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.write_session(directory, "world")
            (directory / "paired.jsonl").write_text("")
            (directory / "glove_raw.jsonl").write_text("")
            original = {p.name: p.read_bytes() for p in directory.iterdir()}
            output = directory / "preview"
            message = io.StringIO()
            with contextlib.redirect_stdout(message):
                result = replay.main(["--input", str(directory), "--save-preview", str(output)])
            self.assertEqual(result, 0, message.getvalue())
            self.assertIn("触觉", message.getvalue())
            self.assertIn("仅回放动捕", message.getvalue())
            self.assertTrue((output / "mocap.png").is_file())
            self.assertFalse((output / "tactile.png").exists())
            self.assertEqual({name: (directory / name).read_bytes() for name in original}, original)

    def test_combined_with_only_tactile_does_not_fabricate_a_mocap_window(self):
        from modules.visualization import replay
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory / "paired.jsonl").write_text("")
            (directory / "mocap_raw.jsonl").write_text("")
            (directory / "glove_raw.jsonl").write_text(json.dumps({
                "received_monotonic_ns": 1, "data": {"adc": [7] * 45}}))
            result = replay.main(["--input", str(directory), "--save-preview", str(directory / "preview")])
            self.assertEqual(result, 0)
            self.assertTrue((directory / "preview/tactile.png").is_file())
            self.assertFalse((directory / "preview/mocap.png").exists())

    def test_combined_with_two_unpaired_sources_reports_how_to_view_them_separately(self):
        from modules.visualization import replay
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.write_session(directory)
            (directory / "paired.jsonl").write_text("")
            (directory / "glove_raw.jsonl").write_text(json.dumps({
                "received_monotonic_ns": 1, "data": {"adc": [7] * 45}}))
            message = io.StringIO()
            with contextlib.redirect_stdout(message):
                result = replay.main(["--input", str(directory), "--save-preview", str(directory / "preview")])
            self.assertEqual(result, 1)
            self.assertIn("workflow/display/mocap.py", message.getvalue())
            self.assertIn("workflow/display/tactile.py", message.getvalue())
            self.assertEqual((directory / "paired.jsonl").read_text(), "")

    def test_corrupt_existing_pairs_are_reported_instead_of_silently_using_raw_data(self):
        from modules.visualization import replay
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.write_session(directory)
            (directory / "paired.jsonl").write_text('{"broken": true}')
            message = io.StringIO()
            with contextlib.redirect_stdout(message):
                result = replay.main(["--input", str(directory), "--save-preview", str(directory / "preview")])
            self.assertEqual(result, 1)
            self.assertIn("paired.jsonl 第 1 行", message.getvalue())
            self.assertFalse((directory / "preview/mocap.png").exists())


if __name__ == "__main__":
    unittest.main()
