"""Exercise the network map with deterministic synthetic exports."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from PIL import Image

from visualizations import plot_network as network


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.network = network.load_network(network.FIXTURES)

    def assert_invalid(self, name, mutate, message):
        document = json.loads((network.FIXTURES / name).read_text(encoding="utf-8"))
        mutate(document)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / name
            path.write_text(json.dumps(document), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, message):
                network.load_features(path, *network.SCHEMAS[name])

    def test_valid_exports(self):
        self.assertEqual(self.network.keys(), network.SCHEMAS.keys())
        self.assertEqual(len(self.network["network_nodes.geojson"]), 5)
        self.assertEqual(len(self.network["network_pipes.geojson"]), 4)

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "Missing input file: .*network_nodes.geojson"):
                network.load_network(Path(directory))

    def test_invalid_collection_and_feature(self):
        name = "network_nodes.geojson"
        self.assert_invalid(name, lambda data: data.update(features={}), "FeatureCollection")
        self.assert_invalid(name, lambda data: data["features"].__setitem__(0, []), "feature 1")

    def test_missing_properties(self):
        self.assert_invalid("network_nodes.geojson",
                            lambda data: data["features"][0]["properties"].pop("node_type"),
                            "missing required properties: node_type")

    def test_invalid_geometry(self):
        for key, value, message in (
            ("type", "Point", "expected LineString"),
            ("coordinates", [[0, 1], [2, False]], "invalid LineString coordinates"),
            ("coordinates", [[0, 1]], "invalid LineString coordinates"),
            ("coordinates", [[0, 1], [2, float("inf")]], "invalid LineString coordinates"),
        ):
            with self.subTest(key=key, value=value):
                self.assert_invalid("network_pipes.geojson",
                                    lambda data: data["features"][0]["geometry"].update({key: value}),
                                    message)

    def test_invalid_timestamps(self):
        for field, value, message in (
            ("start_ts", "2019-02-30T00:00:00", "start_ts must be an ISO local timestamp"),
            ("peak_ts", "2018-06-01T00:00:00+00:00", "peak_ts must be an ISO local timestamp"),
            ("end_ts", "2017-07-01T00:00:00", "end_ts precedes start_ts"),
        ):
            with self.subTest(field=field):
                self.assert_invalid("leaks.geojson",
                                    lambda data: data["features"][0]["properties"].update({field: value}),
                                    message)

    def test_pressure_sensor_filter(self):
        points = network.pressure_sensors(self.network["sensors.geojson"])
        self.assertEqual(points, [[30, 30], [180, 100]])

    def test_active_leaks_and_shared_pipe(self):
        leaks = self.network["leaks.geojson"]
        new, carryover = network.classify_leaks(leaks, 2019)
        self.assertEqual(set(new), {"p1", "p3"})
        self.assertEqual(set(carryover), {"p1"})
        self.assertEqual(new["p1"], carryover["p1"])
        new, carryover = network.classify_leaks(leaks, 2018)
        self.assertEqual(set(new), {"p1", "p2"})
        self.assertFalse(carryover)

    def test_plot_layers_and_labels(self):
        figure = network.draw_network(self.network, 2019, synthetic=True)
        ax = figure.axes[0]
        self.assertEqual(ax.get_aspect(), 1)
        self.assertIn("SYNTHETIC TEST DATA", figure.texts[0].get_text())
        self.assertEqual({text.get_text() for text in ax.texts}, {"R1", "T1"})
        legend = figure.legends[0]
        labels = [text.get_text() for text in legend.get_texts()]
        self.assertEqual(labels.count("Leak started in 2019"), 1)
        self.assertEqual(labels.count("Leak carried into 2019"), 1)
        figure.canvas.draw()
        renderer = figure.canvas.get_renderer()
        legend_bounds = legend.get_window_extent(renderer)
        x_label_bounds = ax.xaxis.label.get_window_extent(renderer)
        self.assertGreaterEqual(x_label_bounds.y0 - legend_bounds.y1, 10)
        for artist in (legend, ax.xaxis.label, ax.yaxis.label):
            bounds = artist.get_window_extent(renderer)
            self.assertTrue(figure.bbox.contains(bounds.x0, bounds.y0))
            self.assertTrue(figure.bbox.contains(bounds.x1, bounds.y1))

    def test_cli_outputs_keep_report_files_intact(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            for extension in ("png", "pdf"):
                (output / f"network_map_2019.{extension}").write_bytes(b"report")
            with contextlib.redirect_stdout(io.StringIO()):
                network.main(["--input-dir", str(network.FIXTURES),
                              "--output-dir", directory, "--synthetic"])
            synthetic = output / "synthetic"
            with Image.open(synthetic / "synthetic_network_map_2019.png") as image:
                self.assertEqual(image.format, "PNG")
                self.assertAlmostEqual(image.info["dpi"][0], 300, places=1)
            self.assertTrue((synthetic / "synthetic_network_map_2019.pdf").read_bytes()
                            .startswith(b"%PDF-"))
            for extension in ("png", "pdf"):
                self.assertEqual((output / f"network_map_2019.{extension}").read_bytes(), b"report")

    def test_cli_requires_overwrite_to_regenerate_synthetic_figures(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            synthetic = output / "synthetic"
            synthetic.mkdir()
            for extension in ("png", "pdf"):
                (output / f"network_map_2019.{extension}").write_bytes(b"report")
                (synthetic / f"synthetic_network_map_2019.{extension}").write_bytes(b"old preview")
            args = ["--input-dir", str(network.FIXTURES), "--output-dir", directory, "--synthetic"]
            with contextlib.redirect_stderr(io.StringIO()) as errors:
                with self.assertRaises(SystemExit):
                    network.main(args)
            self.assertIn("Use --overwrite", errors.getvalue())
            for extension in ("png", "pdf"):
                path = synthetic / f"synthetic_network_map_2019.{extension}"
                self.assertEqual(path.read_bytes(), b"old preview")
            with contextlib.redirect_stdout(io.StringIO()):
                network.main([*args, "--overwrite"])
            self.assertTrue((synthetic / "synthetic_network_map_2019.png").read_bytes()
                            .startswith(b"\x89PNG"))
            self.assertTrue((synthetic / "synthetic_network_map_2019.pdf").read_bytes()
                            .startswith(b"%PDF-"))
            for extension in ("png", "pdf"):
                self.assertEqual((output / f"network_map_2019.{extension}").read_bytes(), b"report")

    def test_overwrite_keeps_existing_files_if_rendering_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            paths = [output / f"network_map_2019.{ext}" for ext in ("png", "pdf")]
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
                network.save_map(figure, output, 2019, synthetic=False, overwrite=True)
            self.assertEqual([path.read_bytes() for path in paths], [b"existing figure"] * 2)
            self.assertEqual(set(output.iterdir()), set(paths))

    def test_fixture_flag_is_required(self):
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            with self.assertRaises(SystemExit):
                network.main(["--input-dir", str(network.FIXTURES)])
        self.assertIn("require --synthetic", errors.getvalue())
