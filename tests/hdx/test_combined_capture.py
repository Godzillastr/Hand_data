"""BLE protocol, SDK network reception, timestamp matching and recording."""

import argparse
import asyncio
import csv
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
from modules.common import capture

# Independent SDK wire fixture, frame 42, timestamp 1000, two scatter markers.
FRAME = bytes.fromhex(
    "082a 10e807 1a17 0807 120462616c6c 1d0000a03f 25000020c0 2d00007040 "
    "1a11 082a 1d00000000 250000003f 2d000080bf 309003 38f403"
)


def sample(source, sequence, milliseconds, data=None):
    return capture.Sample(source, sequence, sequence, int(milliseconds * 1_000_000), data or {})


def arguments():
    return argparse.Namespace(
        demo=False, coordinate_unit="unknown", up_axis="unknown",
        mocap_host="127.0.0.1", sdk_port=6868, mocap_only=False,
        connect_timeout=0.5, data_timeout=0.5, max_delta_ms=30, print_hz=1,
        duration=None,
        name="TG629-L", address=None, uuid=capture.NOTIFY_UUID,
    )


class TemporaryOutput:
    def setUp(self):
        self.temp_root = (ROOT / ".tmp_combined_tests").resolve()
        self.temp_root.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=self.temp_root)
        self.directory = Path(self.temp.name).resolve()
        self.assertTrue(self.directory.is_relative_to(self.temp_root))

    def tearDown(self):
        self.assertTrue(self.directory.resolve().is_relative_to(self.temp_root))
        self.temp.cleanup()


class ProtocolTests(unittest.TestCase):
    def test_a5_fragmentation_noise_corruption_and_multiple_frames(self):
        payload = b"".join(i.to_bytes(2, "big") for i in range(45))
        frame = b"\xa5\x00\x5f\x03" + payload
        frame += bytes([sum(frame) & 255])
        bad = frame[:-1] + bytes([frame[-1] ^ 255])
        decoder = capture.A5Decoder()
        self.assertEqual(decoder.feed(b"noise" + frame[:2]), [])
        self.assertEqual(decoder.feed(frame[2:61]), [])
        result = decoder.feed(frame[61:] + bad + frame + frame)
        self.assertEqual(result, [list(range(45))] * 3)
        self.assertEqual(decoder.bad_checksums, 1)
        self.assertLessEqual(len(decoder.buffer), 3)


class PairingTests(unittest.TestCase):
    def test_waits_for_future_frame_and_selects_closest(self):
        pairer = capture.Pairer(30)
        pairer.add(sample("mocap", 1, 80))
        pairer.add(sample("glove", 1, 100))
        self.assertEqual(pairer.ready(120_000_000), [])
        pairer.add(sample("mocap", 2, 106))
        record = pairer.ready(130_000_000)[0]
        self.assertTrue(record["matched"])
        self.assertEqual(record["mocap"]["sequence"], 2)
        self.assertEqual(record["delta_ms"], 6)

    def test_stale_frames_do_not_create_coordinates(self):
        pairer = capture.Pairer(10)
        pairer.add(sample("mocap", 1, 50))
        pairer.add(sample("glove", 1, 100))
        record = pairer.ready(110_000_000)[0]
        self.assertFalse(record["matched"])
        self.assertIsNone(record["mocap"])
        self.assertIsNone(record["delta_ms"])

    def test_flush_and_mocap_reuse_are_explicit(self):
        pairer = capture.Pairer(10)
        pairer.add(sample("mocap", 1, 100))
        pairer.add(sample("glove", 1, 99))
        pairer.add(sample("glove", 2, 102))
        records = pairer.ready(103_000_000, flush=True)
        self.assertEqual([record["delta_ms"] for record in records], [1, -2])


class LoopbackTests(TemporaryOutput, unittest.IsolatedAsyncioTestCase):
    async def test_sdk_and_ble_notifications_are_recorded_and_paired_together(self):
        import zmq.asyncio

        args = arguments()
        args.duration = 0.3
        context = zmq.asyncio.Context()
        publisher = context.socket(zmq.XPUB)
        publisher.setsockopt(zmq.LINGER, 0)
        args.sdk_port = publisher.bind_to_random_port("tcp://127.0.0.1")
        recorder = capture.Recorder(self.directory / "combined", args)
        device = types.SimpleNamespace(name="TG629-L", address="00:11:22:33:44:55")
        wire = b"\xa5\x00\x5f\x03" + b"".join(i.to_bytes(2, "big") for i in range(45))
        wire += bytes([sum(wire) & 255])

        # Only physical BLE discovery/GATT are replaced. The production receive
        # callback, fragmentation decoder, SDK socket, pairer and files all run.
        class Scanner:
            @staticmethod
            async def find_device_by_filter(predicate, timeout):
                return device if predicate(device, types.SimpleNamespace(local_name=device.name)) else None

        class Client:
            def __init__(self, found, timeout):
                self.is_connected = False
                self.notifications = None

            async def __aenter__(self):
                self.is_connected = True
                return self

            async def __aexit__(self, *exc):
                self.is_connected = False
                await self.stop_notify(args.uuid)

            async def write_gatt_char(self, uuid, data, response):
                if uuid != "0000fff2-0000-1000-8000-00805f9b34fb" or data != b"\x01" or response:
                    raise ValueError("incorrect BLE keepalive")

            async def start_notify(self, uuid, callback):
                if uuid != "0000fff1-0000-1000-8000-00805f9b34fb":
                    raise ValueError("incorrect BLE characteristic")

                async def notify():
                    while self.is_connected:
                        callback(None, wire[:17])
                        callback(None, wire[17:])
                        await asyncio.sleep(0.005)
                self.notifications = asyncio.create_task(notify())

            async def stop_notify(self, uuid):
                if self.notifications:
                    self.notifications.cancel()
                    await asyncio.gather(self.notifications, return_exceptions=True)

        async def publish():
            await publisher.recv()
            for n in range(40):
                await publisher.send(bytes([8, 42 + n]) + FRAME[2:])
                await asyncio.sleep(0.005)

        server = asyncio.create_task(publish())
        try:
            with patch("bleak.BleakClient", Client), patch("bleak.BleakScanner", Scanner):
                await capture.run(args, recorder)
            meta = json.loads((recorder.directory / "metadata.json").read_text())
            self.assertTrue(meta["capture_ok"])
            self.assertGreater(meta["counts"]["glove"], 10)
            self.assertGreater(meta["counts"]["paired_with_markers"], 10)
            pairs = [json.loads(line) for line in (recorder.directory / "paired.jsonl").read_text().splitlines()]
            self.assertEqual(len(pairs), meta["counts"]["glove"])
            matched = [p for p in pairs if p["matched"]]
            self.assertTrue(matched)
            for p in matched:
                self.assertEqual(p["glove"]["data"]["adc"], list(range(45)))
                self.assertEqual(p["mocap"]["data"]["markers"][0]["name"], "ball")
                self.assertLessEqual(abs(p["delta_ms"]), 30)
        finally:
            server.cancel()
            await asyncio.gather(server, return_exceptions=True)
            publisher.close()
            context.term()
            recorder.close()

    async def test_sdk_scatter_reception_rejects_bad_frames_and_counts_gaps(self):
        import zmq.asyncio

        args = arguments()
        recorder = capture.Recorder(self.directory / "network", args)
        receiver = capture.Capture(args, recorder)
        context = zmq.asyncio.Context()
        publisher = context.socket(zmq.XPUB)
        publisher.setsockopt(zmq.LINGER, 0)
        args.sdk_port = publisher.bind_to_random_port("tcp://127.0.0.1")
        task = asyncio.create_task(receiver.mocap())
        try:
            # XPUB subscription acknowledgement avoids arbitrary startup sleeps.
            await asyncio.wait_for(publisher.recv(), 2)
            for packet in (b"\xff", FRAME, FRAME, bytes.fromhex("082c 1001"), bytes.fromhex("0801 1002")):
                await publisher.send(packet)
            received = await asyncio.wait_for(receiver.queue.get(), 2)
            self.assertEqual(received.data["markers"][0]["id"], 7)
            self.assertEqual(received.data["markers"][0]["name"], "ball")
            self.assertEqual(received.data["markers"][1]["z"], -1)
            self.assertEqual(received.data["source_timestamp"], 1000)
            self.assertGreater(received.received_monotonic_ns, 0)
            empty = await asyncio.wait_for(receiver.queue.get(), 2)
            self.assertEqual(empty.data["frame_number"], 44)
            self.assertEqual(empty.data["markers"], [])
            restarted = await asyncio.wait_for(receiver.queue.get(), 2)
            self.assertEqual(restarted.data["frame_number"], 1)
            self.assertEqual(receiver.mocap_frame_gaps, 1)
            self.assertEqual(receiver.mocap_duplicate_frames, 1)
            self.assertEqual(receiver.mocap_stream_resets, 1)
            self.assertEqual(receiver.protocol_errors, 1)
            self.assertEqual((recorder.directory / "mocap_unrecognized_frame.bin").read_bytes(), b"\xff")

            # Exercise SDK data through the real recorder and matching boundary.
            recorder.raw(received)
            pairer = capture.Pairer(30)
            pairer.add(received)
            pairer.add(capture.make_sample("glove", 1, {"adc": list(range(45))},
                                          (received.received_unix_ns, received.received_monotonic_ns)))
            recorder.pair(pairer.ready(received.received_monotonic_ns, flush=True)[0])
            recorder.flush()
            with (recorder.directory / "paired.csv").open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual([row["marker_id"] for row in rows], ["7", "42"])
            self.assertEqual(rows[0]["marker_name"], "ball")
            self.assertEqual(rows[0]["mocap_source_timestamp"], "1000")
            self.assertEqual(rows[1]["adc_45"], "44")
        finally:
            receiver.stop.set()
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            publisher.close()
            context.term()
            recorder.close()

    async def test_frames_without_any_assets_are_an_unsuccessful_capture(self):
        import zmq.asyncio

        args = arguments()
        args.mocap_only = True
        args.duration = 0.2
        context = zmq.asyncio.Context()
        publisher = context.socket(zmq.XPUB)
        publisher.setsockopt(zmq.LINGER, 0)
        args.sdk_port = publisher.bind_to_random_port("tcp://127.0.0.1")
        recorder = capture.Recorder(self.directory / "empty", args)
        task = asyncio.create_task(capture.run(args, recorder))
        try:
            await asyncio.wait_for(publisher.recv(), 2)
            await publisher.send(bytes.fromhex("0801"))
            with self.assertRaisesRegex(RuntimeError, "没有散点、刚体或骨架资产"):
                await task
            meta = json.loads((recorder.directory / "metadata.json").read_text())
            self.assertFalse(meta["capture_ok"])
            self.assertEqual(meta["counts"]["mocap"], 1)
            self.assertEqual(meta["counts"]["mocap_with_markers"], 0)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            publisher.close()
            context.term()
            recorder.close()

    async def test_cancellation_drains_records_and_closes_files(self):
        args = arguments()
        args.demo = True
        args.duration = None
        recorder = capture.Recorder(self.directory / "cancel", args)
        task = asyncio.create_task(capture.run(args, recorder))
        await asyncio.sleep(0.08)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(all(stream.closed for stream in recorder.files.values()))
        metadata = json.loads((recorder.directory / "metadata.json").read_text(encoding="utf-8"))
        self.assertGreater(metadata["counts"]["glove"], 0)
        self.assertEqual(metadata["counts"]["glove"], metadata["counts"]["paired"])
        self.assertIsNone(metadata["fatal_error"])

    async def test_shutdown_records_notifications_during_producer_cleanup(self):
        args = arguments()
        args.duration = 0.05
        recorder = capture.Recorder(self.directory / "late_notification", args)

        async def glove(receiver):
            receiver.emit(capture.make_sample("glove", 1, {"adc": [1] * 45}))
            try:
                await receiver.stop.wait()
            finally:
                # GATT unsubscribe/disconnect can await while notifications arrive.
                await asyncio.sleep(0.04)
                receiver.emit(capture.make_sample("glove", 2, {"adc": [2] * 45}))

        async def mocap(receiver):
            receiver.emit(capture.make_sample("mocap", 1, {
                "frame_number": 1, "markers": [{"id": 7, "x": 1, "y": 2, "z": 3}],
            }))
            await receiver.stop.wait()

        with patch.object(capture.Capture, "glove", glove), patch.object(capture.Capture, "mocap", mocap):
            await capture.run(args, recorder)
        frames = [json.loads(line) for line in (recorder.directory / "glove_raw.jsonl").read_text().splitlines()]
        self.assertEqual([frame["sequence"] for frame in frames], [1, 2])
        meta = json.loads((recorder.directory / "metadata.json").read_text())
        self.assertEqual(meta["counts"]["glove"], 2)
        self.assertEqual(meta["counts"]["paired"], 2)
        self.assertTrue(all(stream.closed for stream in recorder.files.values()))


class EndToEndTests(TemporaryOutput, unittest.TestCase):
    def test_mocap_only_demo_saves_without_bluetooth_or_fake_tactile_data(self):
        result = subprocess.run([
            sys.executable, "-S", "-m", "modules.common.capture",
            "--demo", "--mocap-only", "--duration", "0.15",
            "--output", str(self.directory / "mocap_only"),
        ], capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        session, = (self.directory / "mocap_only").iterdir()
        meta = json.loads((session / "metadata.json").read_text())
        self.assertTrue(meta["capture_ok"])
        self.assertGreater(meta["counts"]["mocap"], 5)
        self.assertEqual(meta["counts"]["glove"], 0)
        self.assertEqual(meta["counts"]["paired"], 0)
        self.assertEqual((session / "glove_raw.jsonl").read_text(), "")
        self.assertEqual((session / "paired.jsonl").read_text(), "")

    def test_no_sdk_frames_returns_failure_and_records_diagnostics(self):
        result = subprocess.run([
            sys.executable, "-m", "modules.common.capture",
            "--mocap-only", "--sdk-port", "1", "--duration", "0.15",
            "--output", str(self.directory / "no_frames"),
        ], capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1, result.stderr)
        session, = (self.directory / "no_frames").iterdir()
        meta = json.loads((session / "metadata.json").read_text())
        self.assertFalse(meta["capture_ok"])
        self.assertIn("未收到动捕帧", meta["fatal_error"])

    def test_demo_outputs_raw_and_paired_records_without_loss(self):
        result = subprocess.run([
            sys.executable, "-m", "modules.common.capture",
            "--demo", "--duration", "0.4", "--print-hz", "0.1",
            "--output", str(self.directory / "sessions"),
        ], capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        session, = (self.directory / "sessions").iterdir()
        meta = json.loads((session / "metadata.json").read_text(encoding="utf-8"))
        glove = [json.loads(line) for line in (session / "glove_raw.jsonl").read_text().splitlines()]
        mocap = [json.loads(line) for line in (session / "mocap_raw.jsonl").read_text().splitlines()]
        pairs = [json.loads(line) for line in (session / "paired.jsonl").read_text().splitlines()]
        self.assertEqual(meta["mode"], "demo")
        self.assertIsNone(meta["fatal_error"])
        self.assertGreater(len(glove), 10)
        self.assertGreater(len(mocap), 10)
        self.assertEqual(len(glove), len(pairs))
        self.assertEqual(meta["counts"]["glove"], len(glove))
        self.assertTrue(all(len(frame["data"]["adc"]) == 45 for frame in glove))
        self.assertTrue(all(frame["mode"] == "demo" for frame in pairs))
        for record in pairs:
            if record["matched"]:
                self.assertLessEqual(abs(record["delta_ms"]), 30)
                self.assertEqual(len(record["mocap"]["data"]["markers"]), 5)
        with (session / "paired.csv").open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len({row["glove_sequence"] for row in rows}), len(glove))
        self.assertTrue(all("adc_45" in row and row["mode"] == "demo" for row in rows))


if __name__ == "__main__":
    unittest.main()
