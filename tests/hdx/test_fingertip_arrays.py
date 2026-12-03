"""Live ADC heatmaps and rolling curves, without a Bluetooth connection."""

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


from modules.glove import live_view as live


class LivePlotTests(unittest.TestCase):
    def setUp(self):
        self.plot = live.FingertipArrays(plt, 500, device_name="test")

    def tearDown(self):
        self.plot.close()
        plt.close(self.plot.figure)

    def test_new_frame_displays_exact_adc_and_five_channel_group_means(self):
        self.plot.update_frame([str(i) for i in range(45)])
        np.testing.assert_array_equal(self.plot.images[1].get_array(),
                                      [[9, 10, 11], [12, 13, 14], [15, 16, 17]])
        lines = getattr(self.plot, "trend_lines", [])
        self.assertEqual(len(lines), 5, "实时窗口应包含五组平均 ADC 曲线")
        self.assertEqual([line.get_ydata()[-1] for line in lines], [4, 13, 22, 31, 40])

    def test_history_evicts_expired_samples_and_moves_time_axis(self):
        for second, value in ((1, 10), (30, 20), (32, 30)):
            self.plot.update_frame([value] * 45, now=self.plot.started + second)
        np.testing.assert_allclose(self.plot.trend_lines[0].get_xdata(), [30, 32])
        np.testing.assert_allclose(self.plot.trend_lines[0].get_ydata(), [20, 30])
        np.testing.assert_allclose(self.plot.trend_axes.get_xlim(), [2, 32])

    def test_ticks_without_a_new_frame_do_not_extend_curves(self):
        frames = iter(([9] * 45, None))
        self.plot.receiver = type("Receiver", (), {
            "connected": True,
            "get_data": lambda receiver: next(frames),
            "stop": lambda receiver: None,
        })()
        with patch.object(live.time, "monotonic", return_value=self.plot.started + 1):
            self.plot.tick()
        self.assertTrue(hasattr(self.plot, "trend_lines"), "缺少实时曲线")
        with patch.object(live.time, "monotonic", return_value=self.plot.started + 4):
            self.plot.tick()
        self.assertEqual(len(self.plot.trend_lines[0].get_xdata()), 1)
        self.assertIn("无新数据", self.plot.status.get_text())

    def test_invalid_frame_does_not_append_a_curve_sample(self):
        self.plot.update_frame([12] * 45)
        self.assertTrue(hasattr(self.plot, "trend_lines"), "缺少实时曲线")
        for frame in ([0] * 44, [float("nan")] * 45):
            with self.assertRaises(ValueError):
                self.plot.update_frame(frame)
        np.testing.assert_allclose(self.plot.trend_lines[0].get_ydata(), [12])

    def test_history_window_rejects_nonpositive_or_nonfinite_duration(self):
        for value in (0, -1, float("inf"), float("nan")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                live.FingertipArrays(plt, 500, history_seconds=value)


if __name__ == "__main__":
    unittest.main()
