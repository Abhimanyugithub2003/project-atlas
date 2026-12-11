"""CLI runner for video files, camera input, and live directory frame streams."""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Iterator

import cv2
import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from candidate.vision.grounder import WhiteSheetGrounder, create_grounder
    from candidate.vision.pipeline import VisionPipeline
else:
    from .grounder import WhiteSheetGrounder, create_grounder
    from .pipeline import VisionPipeline


ROOT = Path(__file__).resolve().parents[2]
VISION_DIR = Path(__file__).resolve().parent
IMAGE_SUFFIXES = {".bmp", ".jpeg", ".jpg", ".png", ".tif", ".tiff"}
PREVIEW_WINDOW_NAME = "Prompt-driven segmentation"


def load_dotenv() -> None:
    for path in (ROOT / ".env", VISION_DIR / ".env"):
        if not path.is_file():
            continue
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            key = name.strip()
            if not os.environ.get(key):
                os.environ[key] = value.strip().strip("\"'")


def parse_mock_box(value: str | None) -> tuple[float, float, float, float] | None:
    if value is None:
        return None
    try:
        values = [float(part.strip()) for part in value.split(",")]
    except ValueError as exc:
        raise argparse.ArgumentTypeError("mock box must be four comma-separated numbers") from exc
    if len(values) != 4:
        raise argparse.ArgumentTypeError("mock box must be four comma-separated numbers")
    return (values[0], values[1], values[2], values[3])


def ensure_preview_support() -> None:
    try:
        cv2.namedWindow(PREVIEW_WINDOW_NAME, cv2.WINDOW_NORMAL)
        cv2.destroyWindow(PREVIEW_WINDOW_NAME)
    except cv2.error as exc:
        raise RuntimeError(
            "`--display` requires GUI-enabled OpenCV. Install `opencv-python` from "
            "candidate\\vision\\requirements.txt; `opencv-python-headless` cannot open windows."
        ) from exc


def annotate_frame(
    frame: np.ndarray,
    result: dict[str, Any],
    success_label: str = "FOUND IT",
) -> np.ndarray:
    output = frame.copy()
    mask = result["mask"]
    if isinstance(mask, np.ndarray) and np.any(mask):
        overlay = output.copy()
        overlay[mask > 0] = (40, 220, 80)
        output = cv2.addWeighted(output, 0.65, overlay, 0.35, 0)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(output, contours, -1, (20, 255, 80), 2)

        cx, cy = result["centroid_px"]
        center = (int(round(cx)), int(round(cy)))
        cv2.drawMarker(output, center, (0, 0, 255), cv2.MARKER_CROSS, 18, 2)
        angle = np.deg2rad(float(result["orientation_deg"]))
        box = result["bbox"]
        length = max(24, int(max(box[2], box[3]) * 0.65))
        end = (
            int(round(cx + length * np.cos(angle))),
            int(round(cy + length * np.sin(angle))),
        )
        cv2.arrowedLine(output, center, end, (255, 80, 20), 2, tipLength=0.25)
        x, y, width, height = box
        cv2.rectangle(output, (x, y), (x + width - 1, y + height - 1), (255, 220, 0), 2)

    status = str(result["status"])
    color = (0, 200, 0) if status == "TRACKING" else (0, 180, 255) if status == "REACQUIRING" else (0, 0, 255)
    display_status = success_label if status == "TRACKING" else status
    font = cv2.FONT_HERSHEY_SIMPLEX
    font_scale = 0.7
    thickness = 2
    text_width = cv2.getTextSize(display_status, font, font_scale, thickness)[0][0]
    label_right = min(output.shape[1] - 8, max(230, 24 + text_width))
    cv2.rectangle(output, (8, 8), (label_right, 44), (25, 25, 25), -1)
    cv2.putText(output, display_status, (16, 33), font, font_scale, color, thickness)
    cv2.putText(
        output,
        f"{float(result['fps_instant']):.1f} FPS",
        (output.shape[1] - 140, 30),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (255, 255, 255),
        2,
    )
    return output


def _directory_frames(path: Path, fps: float) -> Iterator[tuple[np.ndarray, float]]:
    files = sorted(file for file in path.iterdir() if file.suffix.lower() in IMAGE_SUFFIXES)
    for index, file in enumerate(files):
        frame = cv2.imread(str(file), cv2.IMREAD_COLOR)
        if frame is None:
            print(f"Skipping unreadable frame: {file}", file=sys.stderr)
            continue
        yield frame, index / fps


def iter_input_frames(args: argparse.Namespace) -> tuple[Iterator[tuple[np.ndarray, float]], float, str]:
    if args.video:
        capture = cv2.VideoCapture(args.video)
        if not capture.isOpened():
            raise RuntimeError(f"Could not open video file: {args.video}")
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        if not math.isfinite(fps) or fps <= 0:
            fps = 30.0

        def video_frames() -> Iterator[tuple[np.ndarray, float]]:
            index = 0
            try:
                while True:
                    ok, frame = capture.read()
                    if not ok:
                        break
                    timestamp = float(capture.get(cv2.CAP_PROP_POS_MSEC)) / 1000.0
                    if timestamp <= 0 and index:
                        timestamp = index / fps
                    yield frame, timestamp
                    index += 1
            finally:
                capture.release()

        return video_frames(), fps, Path(args.video).stem

    live_value = args.live
    live_path = Path(live_value)
    if live_path.is_dir():
        return _directory_frames(live_path, args.live_fps), args.live_fps, live_path.name

    camera = live_value.split(":", 1)[1] if live_value.startswith("camera:") else live_value
    try:
        camera_index = int(camera)
    except ValueError as exc:
        raise RuntimeError("--live must be a camera index (for example 0) or a frame-directory path.") from exc
    capture = cv2.VideoCapture(camera_index)
    if not capture.isOpened():
        raise RuntimeError(f"Could not open live camera index {camera_index}.")
    fps = float(capture.get(cv2.CAP_PROP_FPS))
    if not math.isfinite(fps) or fps <= 0:
        fps = 30.0

    def camera_frames() -> Iterator[tuple[np.ndarray, float]]:
        index = 0
        try:
            while True:
                ok, frame = capture.read()
                if not ok:
                    break
                yield frame, index / fps
                index += 1
        finally:
            capture.release()

    return camera_frames(), fps, f"camera-{camera_index}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", help="Plain-English description of the target object.")
    parser.add_argument(
        "--detect-white-sheet",
        action="store_true",
        help="Detect a large white sheet locally without an API or training data.",
    )
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--video", help="Path to a complete video file.")
    inputs.add_argument("--live", help="Camera index (0), camera:0, or a directory of image frames.")
    parser.add_argument("--out-dir", default=str(VISION_DIR / "out"), help="Directory for tracks and overlay video.")
    parser.add_argument("--live-fps", type=float, default=30.0, help="Timestamp rate for frame-directory input.")
    parser.add_argument("--max-frames", type=int, default=0, help="Optional frame limit (0 means no limit).")
    parser.add_argument("--display", action="store_true", help="Show a local preview window.")
    parser.add_argument("--grounder-mode", choices=("api", "mock"), help="Override VISION_GROUNDER_MODE.")
    parser.add_argument("--mock-box", help="Mock normalized box x,y,w,h for offline synthetic tests.")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.detect_white_sheet and args.prompt:
        parser.error("--prompt cannot be used with --detect-white-sheet.")
    if not args.detect_white_sheet and not args.prompt:
        parser.error("--prompt is required unless --detect-white-sheet is used.")
    if not math.isfinite(args.live_fps) or args.live_fps <= 0:
        raise SystemExit("--live-fps must be greater than zero.")
    if args.display:
        ensure_preview_support()
    load_dotenv()
    if args.grounder_mode:
        os.environ["VISION_GROUNDER_MODE"] = args.grounder_mode
    try:
        mock_box = parse_mock_box(args.mock_box)
    except argparse.ArgumentTypeError as exc:
        raise SystemExit(str(exc)) from exc
    grounder = WhiteSheetGrounder() if args.detect_white_sheet else create_grounder(mock_box)
    target_description = "white sheet" if args.detect_white_sheet else args.prompt
    success_label = "WHITE SHEET DETECTED" if args.detect_white_sheet else "FOUND IT"
    frames, fps, input_name = iter_input_frames(args)
    output_dir = Path(args.out_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    tracks_path = output_dir / "tracks.jsonl"
    video_path = output_dir / "annotated.mp4"
    pipeline = VisionPipeline(grounder)
    writer: cv2.VideoWriter | None = None
    frame_count = 0
    tracking_count = 0
    latencies_ms: list[float] = []
    last_grounding_error: str | None = None
    grounding_pending_at_end = False

    try:
        with tracks_path.open("w", encoding="utf-8") as tracks_file:
            for frame, timestamp in frames:
                result = pipeline.process_frame(frame, timestamp, target_description)
                annotated = annotate_frame(frame, result, success_label=success_label)
                frame_writer = writer
                if frame_writer is None:
                    height, width = frame.shape[:2]
                    candidate_writer = cv2.VideoWriter(
                        str(video_path),
                        cv2.VideoWriter.fourcc(*"mp4v"),
                        max(1.0, fps),
                        (width, height),
                    )
                    if not candidate_writer.isOpened():
                        candidate_writer.release()
                        raise RuntimeError("Could not create annotated.mp4 with the installed OpenCV video codec.")
                    frame_writer = candidate_writer
                    writer = frame_writer
                frame_writer.write(annotated)
                serializable = {key: value for key, value in result.items() if key != "mask"}
                tracks_file.write(json.dumps(serializable, separators=(",", ":")) + "\n")
                frame_count += 1
                tracking_count += result["status"] == "TRACKING"
                latencies_ms.append(1000.0 / max(1e-6, float(result["fps_instant"])))
                if result["grounding_error"]:
                    last_grounding_error = str(result["grounding_error"])
                if args.display:
                    cv2.imshow(PREVIEW_WINDOW_NAME, annotated)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
                if args.max_frames and frame_count >= args.max_frames:
                    break
    finally:
        grounding_pending_at_end = pipeline.future is not None and not pipeline.future.done()
        pipeline.close()
        if writer is not None:
            writer.release()
        if args.display:
            cv2.destroyAllWindows()

    if frame_count == 0:
        raise RuntimeError("Input produced no readable frames.")
    average_fps = 1000.0 / float(np.mean(latencies_ms))
    p95_latency = float(np.percentile(latencies_ms, 95))
    print(
        f"Processed {frame_count} frames from {input_name}; tracking={tracking_count}, "
        f"average processing rate={average_fps:.1f} FPS, p95 latency={p95_latency:.2f} ms."
    )
    print(f"Tracks: {tracks_path}")
    print(f"Overlay: {video_path}")
    if last_grounding_error:
        print(f"Grounding warning: {last_grounding_error}", file=sys.stderr)
    elif grounding_pending_at_end:
        print(
            "Grounding request is still running; later frames may be needed for tracking.",
            file=sys.stderr,
        )
    if tracking_count == 0 and (last_grounding_error or grounding_pending_at_end):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
