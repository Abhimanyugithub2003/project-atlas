"""Geometry, absence/re-acquisition, output-artifact, and CPU-rate verification."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from candidate.vision.grounder import (
    Grounding,
    GroundingError,
    MockGrounder,
    WhiteSheetGrounder,
    _parse_grounding,
)
from candidate.vision.pipeline import VisionPipeline
from candidate.vision.runner import annotate_frame, ensure_preview_support, iter_input_frames
from candidate.vision.segmenter_tracker import extract_geometry


VISION_DIR = Path(__file__).resolve().parent
OUT_DIR = VISION_DIR / "out"
IMAGE_SIZE = (640, 480)
MOCK_BOX = (0.16, 0.22, 0.34, 0.45)


def make_frame(center_x: int = 220, visible: bool = True) -> np.ndarray:
    frame = np.full((IMAGE_SIZE[1], IMAGE_SIZE[0], 3), (90, 90, 90), dtype=np.uint8)
    if not visible:
        return frame
    rectangle = ((center_x, 220), (102, 58), 22)
    corners = cv2.boxPoints(rectangle).astype(np.int32)
    cv2.fillConvexPoly(frame, corners, (20, 35, 235))
    cv2.circle(frame, (center_x - 20, 218), 5, (235, 235, 235), -1)
    cv2.circle(frame, (center_x + 18, 220), 4, (10, 10, 10), -1)
    return frame


def sequence_frames() -> list[np.ndarray]:
    frames = []
    for index in range(42):
        if 8 <= index < 21:
            frames.append(make_frame(220, visible=False))
        else:
            offset = index if index < 8 else max(0, index - 21)
            frames.append(make_frame(220 + offset))
    return frames


def benchmark_frame_loop(frame_count: int = 100) -> list[float]:
    pipeline = VisionPipeline(MockGrounder(MOCK_BOX))
    frame_index = 0
    try:
        ready = False
        for frame_index in range(6):
            result = pipeline.process_frame(make_frame(), frame_index / 30.0, "red panel")
            if result["status"] == "TRACKING":
                ready = True
                break
            time.sleep(0.005)
        if not ready:
            raise RuntimeError("Mock grounding did not initialize before the FPS benchmark.")

        latencies_ms = []
        for index in range(1, frame_count + 1):
            frame_index += 1
            frame = make_frame(220 + index)
            started = time.perf_counter()
            result = pipeline.process_frame(frame, frame_index / 30.0, "red panel")
            latencies_ms.append((time.perf_counter() - started) * 1000.0)
            if result["status"] != "TRACKING":
                raise RuntimeError(f"CPU benchmark tracker lost target at frame {frame_index}.")
        return latencies_ms
    finally:
        pipeline.close()


class VisionPipelineTests(unittest.TestCase):
    def test_grounding_response_is_structured(self) -> None:
        visible = _parse_grounding(
            '{"visible":true,"bbox_norm":[0.1,0.2,0.3,0.4],"label":"mug","confidence":0.9}'
        )
        absent = _parse_grounding('{"visible":false,"label":"mug","confidence":0.1}')
        self.assertTrue(visible.visible)
        self.assertEqual(visible.bbox_norm, (0.1, 0.2, 0.3, 0.4))
        self.assertFalse(absent.visible)
        self.assertIsNone(absent.bbox_norm)
        with self.assertRaises(GroundingError):
            _parse_grounding('{"visible":"false","bbox_norm":[0.1,0.2,0.3,0.4]}')
        with self.assertRaises(GroundingError):
            _parse_grounding('{"visible":true,"bbox_norm":["x",0.2,0.3,0.4]}')

    def test_explicit_absent_grounding_clears_previous_mask(self) -> None:
        class AbsentGrounder:
            def __init__(self) -> None:
                self.calls = 0

            def ground(self, frame: np.ndarray, description: str) -> Grounding:
                if frame.size == 0:
                    raise ValueError("The test grounder requires a non-empty image.")
                self.calls += 1
                if self.calls == 1:
                    return Grounding(True, MOCK_BOX, description, 1.0)
                return Grounding(False, None, description, 1.0)

        pipeline = VisionPipeline(AbsentGrounder())
        try:
            first = pipeline.process_frame(make_frame(), 0.0, "red panel")
            time.sleep(0.01)
            tracked = pipeline.process_frame(make_frame(), 1 / 30.0, "red panel")
            pipeline.process_frame(make_frame(visible=False), 2 / 30.0, "red panel")
            time.sleep(0.01)
            absent = pipeline.process_frame(make_frame(visible=False), 3 / 30.0, "red panel")
        finally:
            pipeline.close()

        self.assertIn(first["status"], {"REACQUIRING", "TRACKING"})
        self.assertEqual(tracked["status"], "TRACKING")
        self.assertEqual(absent["status"], "LOST")
        self.assertEqual(absent["area_px"], 0)

    def test_frame_directory_input_uses_shared_frame_sequence(self) -> None:
        with tempfile.TemporaryDirectory(prefix="vision-frames-") as temp_dir:
            frame_dir = Path(temp_dir)
            for index in range(3):
                frame_path = frame_dir / f"frame_{index:03d}.png"
                self.assertTrue(cv2.imwrite(str(frame_path), make_frame(220 + index)))
            args = argparse.Namespace(video=None, live=str(frame_dir), live_fps=20.0)
            frames, fps, name = iter_input_frames(args)
            samples = list(frames)

        self.assertEqual(fps, 20.0)
        self.assertEqual(name, Path(temp_dir).name)
        self.assertEqual(len(samples), 3)
        self.assertEqual([timestamp for _, timestamp in samples], [0.0, 0.05, 0.1])
        self.assertEqual(samples[0][0].shape, (IMAGE_SIZE[1], IMAGE_SIZE[0], 3))

    def test_preview_reports_headless_opencv_clearly(self) -> None:
        with patch.object(cv2, "namedWindow", side_effect=cv2.error("headless build")):
            with self.assertRaisesRegex(RuntimeError, "GUI-enabled OpenCV"):
                ensure_preview_support()

    def test_tracking_preview_displays_found_it(self) -> None:
        frame = np.zeros((IMAGE_SIZE[1], IMAGE_SIZE[0], 3), dtype=np.uint8)
        result = {
            "mask": np.zeros((IMAGE_SIZE[1], IMAGE_SIZE[0]), dtype=np.uint8),
            "status": "TRACKING",
            "fps_instant": 30.0,
        }
        with patch.object(cv2, "putText") as put_text:
            annotate_frame(frame, result)

        labels = [call.args[1] for call in put_text.call_args_list]
        self.assertIn("FOUND IT", labels)
        self.assertIn("30.0 FPS", labels)

    def test_white_sheet_grounder_finds_large_bright_rectangle_without_api(self) -> None:
        frame = np.zeros((IMAGE_SIZE[1], IMAGE_SIZE[0], 3), dtype=np.uint8)
        cv2.rectangle(frame, (190, 80), (450, 410), (245, 245, 245), -1)
        grounder = WhiteSheetGrounder()

        found = grounder.ground(frame, "white sheet")
        absent = grounder.ground(np.zeros_like(frame), "white sheet")

        self.assertTrue(found.visible)
        self.assertIsNotNone(found.bbox_norm)
        self.assertFalse(absent.visible)

    def test_white_sheet_preview_displays_detected_label(self) -> None:
        frame = np.zeros((IMAGE_SIZE[1], IMAGE_SIZE[0], 3), dtype=np.uint8)
        result = {
            "mask": np.zeros((IMAGE_SIZE[1], IMAGE_SIZE[0]), dtype=np.uint8),
            "status": "TRACKING",
            "fps_instant": 30.0,
        }
        with patch.object(cv2, "putText") as put_text:
            annotate_frame(frame, result, success_label="WHITE SHEET DETECTED")

        labels = [call.args[1] for call in put_text.call_args_list]
        self.assertIn("WHITE SHEET DETECTED", labels)

    def test_slow_grounder_does_not_block_frame_call(self) -> None:
        class SlowGrounder:
            def ground(self, frame: np.ndarray, description: str) -> Grounding:
                if frame.size == 0:
                    raise ValueError("The test grounder requires a non-empty image.")
                time.sleep(0.25)
                return Grounding(True, MOCK_BOX, description, 1.0)

        pipeline = VisionPipeline(SlowGrounder())
        frame = make_frame()
        try:
            started = time.perf_counter()
            result = pipeline.process_frame(frame, 0.0, "red panel")
            elapsed = time.perf_counter() - started
        finally:
            pipeline.close()
        self.assertEqual(result["status"], "REACQUIRING")
        self.assertLess(elapsed, 0.15)

    def test_mask_geometry_matches_pixel_ground_truth(self) -> None:
        mask = np.zeros((240, 320), dtype=np.uint8)
        polygon = cv2.boxPoints(((157.0, 111.0), (92.0, 34.0), 27.0)).astype(np.int32)
        cv2.fillConvexPoly(mask, polygon, 255)
        geometry = extract_geometry(mask)
        ys, xs = np.nonzero(mask)
        points = np.column_stack((xs, ys)).astype(np.float64)
        expected_center = points.mean(axis=0)
        covariance = np.cov(points, rowvar=False, bias=True)
        eigenvalues, eigenvectors = np.linalg.eigh(covariance)
        major_axis = eigenvectors[:, int(np.argmax(eigenvalues))]
        expected_angle = math.degrees(math.atan2(major_axis[1], major_axis[0]))
        measured_center = geometry["centroid_px"]
        measured_angle = geometry["orientation_deg"]
        if measured_center is None or measured_angle is None:
            self.fail("A non-empty shape must have a centroid and principal-axis angle.")
        angle_error = abs(((measured_angle - expected_angle + 90) % 180) - 90)

        self.assertEqual(geometry["area_px"], int(np.count_nonzero(mask)))
        self.assertAlmostEqual(measured_center[0], expected_center[0], places=9)
        self.assertAlmostEqual(measured_center[1], expected_center[1], places=9)
        self.assertLess(angle_error, 1e-8)
        self.assertAlmostEqual(geometry["area_pct"], 100 * np.count_nonzero(mask) / mask.size)

    def test_lost_reacquiring_tracking_and_nonblocking_frame_api(self) -> None:
        pipeline = VisionPipeline(MockGrounder(MOCK_BOX), reacquire_interval_frames=8)
        statuses: list[str] = []
        lost_records: list[dict[str, object]] = []
        tracking_records = []
        try:
            for index, frame in enumerate(sequence_frames()):
                result = pipeline.process_frame(frame, index / 30.0, "the red tilted panel")
                statuses.append(result["status"])
                if result["status"] == "LOST":
                    lost_records.append(result)
                if result["status"] == "TRACKING":
                    tracking_records.append(result)
                time.sleep(0.004)
        finally:
            pipeline.close()

        self.assertIn("TRACKING", statuses)
        self.assertIn("LOST", statuses)
        first_lost = statuses.index("LOST")
        reacquiring_after_loss = next(
            (idx for idx in range(first_lost + 1, len(statuses)) if statuses[idx] == "REACQUIRING"),
            None,
        )
        assert reacquiring_after_loss is not None
        self.assertIn("TRACKING", statuses[reacquiring_after_loss + 1 :])
        self.assertTrue(all(record["area_px"] == 0 for record in lost_records))
        self.assertTrue(all(int(record["area_px"]) > 0 for record in tracking_records))

    def test_cpu_tracker_benchmark_at_640_by_480(self) -> None:
        latencies_ms = benchmark_frame_loop()
        self.assertLess(float(np.mean(latencies_ms)), 1000.0 / 15.0)
        self.assertLess(float(np.percentile(latencies_ms, 95)), 1000.0 / 15.0)


def run_end_to_end_demo() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vision-e2e-", dir=OUT_DIR) as temp_dir:
        sample_path = Path(temp_dir) / "sample_input.avi"
        writer = cv2.VideoWriter(
            str(sample_path),
            cv2.VideoWriter.fourcc(*"MJPG"),
            30.0,
            IMAGE_SIZE,
        )
        if not writer.isOpened():
            raise RuntimeError("Could not create the synthetic AVI sample with MJPG codec.")
        try:
            for frame in sequence_frames():
                writer.write(frame)
        finally:
            writer.release()

        command = [
            sys.executable,
            str(VISION_DIR / "runner.py"),
            "--prompt",
            "the tilted red panel",
            "--video",
            str(sample_path),
            "--out-dir",
            str(OUT_DIR),
            "--grounder-mode",
            "mock",
            "--mock-box",
            ",".join(str(value) for value in MOCK_BOX),
        ]
        result = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"End-to-end video runner failed ({result.returncode}):\n{result.stdout}\n{result.stderr}"
            )
        tracks_path = OUT_DIR / "tracks.jsonl"
        records = [json.loads(line) for line in tracks_path.read_text(encoding="utf-8").splitlines()]
        required_fields = {
            "frame_idx",
            "timestamp_ms",
            "status",
            "centroid_px",
            "centroid_norm",
            "bbox",
            "orientation_deg",
            "area_px",
            "area_pct",
            "fps_instant",
            "vlm_sync_age_ms",
        }
        if not records or not required_fields.issubset(records[0]):
            raise RuntimeError("tracks.jsonl is empty or missing required spatial output fields.")
        statuses = [record["status"] for record in records]
        if not {"TRACKING", "LOST", "REACQUIRING"}.issubset(statuses):
            raise RuntimeError(f"Sample run missed a required status transition: {set(statuses)}")
        if any(record["area_px"] != 0 for record in records if record["status"] == "LOST"):
            raise RuntimeError("LOST output must not contain a hallucinated mask area.")
        annotated_path = OUT_DIR / "annotated.mp4"
        if not annotated_path.is_file():
            raise RuntimeError("Expected annotated.mp4 output was not created.")
        capture = cv2.VideoCapture(str(annotated_path))
        try:
            ok, annotated_frame = capture.read()
            if not ok or annotated_frame is None or annotated_frame.shape[:2] != IMAGE_SIZE[::-1]:
                raise RuntimeError("annotated.mp4 could not be decoded at the expected frame size.")
        finally:
            capture.release()
        print(result.stdout.strip())


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(VisionPipelineTests)
    test_result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not test_result.wasSuccessful():
        return 1

    run_end_to_end_demo()
    latencies = benchmark_frame_loop()
    average_ms = float(np.mean(latencies))
    p95_ms = float(np.percentile(latencies, 95))
    print(
        f"CPU tracker benchmark (640x480): {1000.0 / average_ms:.1f} FPS, "
        f"mean={average_ms:.2f} ms, p95={p95_ms:.2f} ms."
    )
    print(f"Generated {OUT_DIR / 'tracks.jsonl'} and {OUT_DIR / 'annotated.mp4'}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
