"""Test timeline loading, plotting, and output safety with synthetic CSVs."""

import contextlib
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import pandas as pd
from PIL import Image

from visualizations import plot_alarm_timeline as timeline


class TimelineTests(unittest.TestCase):
    def setUp(self):
        self.leaks, self.alarms = timeline.load_data(timeline.FIXTURES)

    def assert_bad_export(self, filename, original, replacement, message):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            for name in ("leak_events.csv", "alarm_episodes.csv"):
                shutil.copyfile(timeline.FIXTURES / name, path / name)
            target = path / filename
            target.write_text(target.read_text(encoding="utf-8").replace(original, replacement, 1),
                              encoding="utf-8")
            with self.assertRaisesRegex(ValueError, message):
                timeline.load_data(path)

    def test_valid_exports(self):
        self.assertEqual(self.leaks.columns.tolist(), timeline.LEAK_COLUMNS)
        self.assertEqual(self.alarms.columns.tolist(), timeline.ALARM_COLUMNS)
        self.assertEqual(len(self.leaks), 9)
        self.assertEqual(len(self.alarms), 10)
        self.assertTrue(pd.isna(self.leaks.loc[0, "peak_ts"]))

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "Missing input file: .*leak_events.csv"):
                timeline.load_data(Path(directory))

    def test_missing_columns(self):
        self.assert_bad_export("alarm_episodes.csv", ",outcome,", ",wrong,",
                               "missing required columns: outcome")

    def test_invalid_timestamps(self):
        for value in ("2019-02-30 00:00:00", "2019-01-01T00:00:00Z", ""):
            with self.subTest(value=value):
                self.assert_bad_export("alarm_episodes.csv", "2019-01-01 00:00:00", value,
                                       "data row 1: invalid local timestamp in start_ts")
        self.assert_bad_export("leak_events.csv", "2019-05-10 00:00:00", "invalid",
                               "invalid local timestamp in peak_ts")

    def test_reversed_interval(self):
        self.assert_bad_export("leak_events.csv", "2018-07-01 00:00:00", "2018-03-01 00:00:00",
                               "end_ts precedes start_ts")

    def test_unknown_detector_and_outcome(self):
        for field, value in (("detector", "threshold_baseline"), ("outcome", "false_alarm")):
            with self.subTest(field=field):
                self.assert_bad_export("alarm_episodes.csv", value, "unknown", f"unsupported {field}")

    def test_leak_clipping_and_classification(self):
        ground, _ = timeline.stack_leaks(self.leaks, 2019)
        by_id = ground.set_index("leak_id")
        self.assertEqual(set(by_id.index), {"2", "3", "4", "5", "6", "7"})
        self.assertEqual(by_id.at["2", "category"], "carryover")
        self.assertEqual(by_id.at["2", "plot_start"], pd.Timestamp("2019-01-01"))
        self.assertEqual(by_id.at["7", "category"], "new")
        self.assertEqual(by_id.at["7", "plot_end"], pd.Timestamp("2020-01-01"))
        next_year, _ = timeline.stack_leaks(self.leaks, 2020)
        self.assertEqual(set(next_year["leak_id"]), {"7", "9"})

    def test_overlapping_leaks_get_distinct_lanes(self):
        ground, lanes = timeline.stack_leaks(self.leaks, 2019)
        by_id = ground.set_index("leak_id")
        self.assertEqual(lanes, 2)
        self.assertNotEqual(by_id.at["3", "lane"], by_id.at["6", "lane"])
        for _, lane in ground.groupby("lane"):
            intervals = list(zip(lane["plot_start"], lane["plot_end"]))
            self.assertTrue(all(end <= next_start
                                for (_, end), (next_start, _) in zip(intervals, intervals[1:])))

    def test_alarm_clipping_preserves_exported_outcomes(self):
        episodes = timeline.clip_intervals(self.alarms, 2019, include_points=True)
        self.assertEqual(len(episodes), 9)
        self.assertEqual(episodes["outcome"].tolist(), self.alarms.loc[episodes.index, "outcome"].tolist())
        self.assertEqual(episodes.loc[2, "outcome"], "false_alarm")  # Inside active leaks.
        self.assertEqual(episodes.loc[0, "plot_start"], episodes.loc[0, "plot_end"])
        self.assertEqual(episodes.loc[4, "plot_start"], pd.Timestamp("2019-01-01"))
        self.assertEqual(episodes.loc[6, "plot_end"], pd.Timestamp("2020-01-01"))

    def test_single_timestamp_alarms_have_visible_markers(self):
        figure = timeline.draw_timeline(self.leaks, self.alarms, 2019)
        baseline = figure.axes[1]
        self.assertEqual([len(group.get_segments()) for group in baseline.collections], [1, 2])
        cusum = figure.axes[2]
        detection_starts = next(line for line in cusum.lines if line.get_marker() == "o")
        self.assertIn(pd.Timestamp("2019-05-04 10:00"), detection_starts.get_xdata())
        self.assertGreater(detection_starts.get_markersize(), 0)
        self.assertFalse(detection_starts.get_clip_on())

    def test_empty_alarm_csv_with_headers_renders_all_detector_lanes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            shutil.copyfile(timeline.FIXTURES / "leak_events.csv", path / "leak_events.csv")
            (path / "alarm_episodes.csv").write_text(",".join(timeline.ALARM_COLUMNS) + "\n", encoding="utf-8")
            leaks, alarms = timeline.load_data(path)
        self.assertTrue(alarms.empty)
        figure = timeline.draw_timeline(leaks, alarms, 2019)
        figure.canvas.draw()
        self.assertEqual([ax.get_ylabel() for ax in figure.axes[1:4]], list(timeline.DETECTORS.values()))

    def test_layout_and_synthetic_label(self):
        dense_leaks = pd.concat([self.leaks] + [self.leaks.iloc[[1]]] * 15, ignore_index=True)
        figure = timeline.draw_timeline(dense_leaks, self.alarms, 2019, synthetic=True)
        figure.canvas.draw()
        renderer = figure.canvas.get_renderer()
        footer = figure.axes[-1]
        bottom = figure.axes[-2]
        legend = footer.get_legend()
        caption = footer.texts[0]
        artists = [legend, caption, *figure.texts, bottom.xaxis.label,
                   *(ax.yaxis.label for ax in figure.axes[:-1])]
        for artist in artists:
            bounds = artist.get_window_extent(renderer)
            self.assertTrue(figure.bbox.contains(bounds.x0, bounds.y0))
            self.assertTrue(figure.bbox.contains(bounds.x1, bounds.y1))
        self.assertGreater(legend.get_window_extent(renderer).y0, caption.get_window_extent(renderer).y1)
        self.assertGreater(bottom.xaxis.label.get_window_extent(renderer).y0,
                           legend.get_window_extent(renderer).y1)
        self.assertEqual([tick.get_text() for tick in bottom.get_xticklabels()],
                         "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())
        self.assertIn("SYNTHETIC TEST DATA", figure.texts[-1].get_text())
        self.assertEqual([text.get_text() for text in legend.get_texts()],
                         ["Leak started in 2019", "Carryover leak", "Detection", "False alarm"])

    def test_png_pdf_generation_with_explicit_overwrite_and_separation(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            for extension in ("png", "pdf"):
                (output / f"alarm_timeline_2019.{extension}").write_bytes(b"report")
            args = ["--input-dir", str(timeline.FIXTURES), "--output-dir", directory, "--synthetic"]
            with contextlib.redirect_stdout(io.StringIO()):
                timeline.main(args)
            synthetic = output / "synthetic"
            png = synthetic / "synthetic_alarm_timeline_2019.png"
            pdf = synthetic / "synthetic_alarm_timeline_2019.pdf"
            for path in (png, pdf):
                path.write_bytes(b"old preview")
            with contextlib.redirect_stderr(io.StringIO()) as errors:
                with self.assertRaises(SystemExit):
                    timeline.main(args)
            self.assertIn("Use --overwrite", errors.getvalue())
            self.assertEqual([p.read_bytes() for p in (png, pdf)], [b"old preview"] * 2)
            with contextlib.redirect_stdout(io.StringIO()):
                timeline.main([*args, "--overwrite"])
            with Image.open(png) as image:
                self.assertEqual(image.format, "PNG")
                self.assertAlmostEqual(image.info["dpi"][0], 300, places=1)
            self.assertTrue(pdf.read_bytes().startswith(b"%PDF-"))
            for extension in ("png", "pdf"):
                self.assertEqual((output / f"alarm_timeline_2019.{extension}").read_bytes(), b"report")

    def test_render_failure_keeps_original_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            paths = [output / f"alarm_timeline_2019.{ext}" for ext in ("png", "pdf")]
            for path in paths:
                path.write_bytes(b"existing figure")
            figure = Mock()

            def render(stream, *, format, dpi):
                self.assertEqual(Path(stream.name).parent, output)
                self.assertEqual(stream.mode, "xb")
                stream.write(b"staged figure")
                if format == "pdf":
                    raise OSError("render failed")

            figure.savefig.side_effect = render
            with self.assertRaisesRegex(OSError, "render failed"):
                timeline.save_timeline(figure, output, 2019, synthetic=False, overwrite=True)
            self.assertEqual([path.read_bytes() for path in paths], [b"existing figure"] * 2)
            self.assertEqual(set(output.iterdir()), set(paths))

    def test_fixture_flag_is_required(self):
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            with self.assertRaises(SystemExit):
                timeline.main(["--input-dir", str(timeline.FIXTURES)])
        self.assertIn("require --synthetic", errors.getvalue())
