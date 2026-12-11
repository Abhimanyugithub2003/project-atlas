"""Shared non-blocking per-frame API used by video and live input runners."""

from __future__ import annotations

import math
import time
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Protocol

import numpy as np

from .grounder import Grounding, GroundingError
from .segmenter_tracker import MaskTracker, TrackUpdate, extract_geometry


class Grounder(Protocol):
    def ground(self, frame: np.ndarray, description: str) -> Grounding: ...


class VisionPipeline:
    def __init__(
        self,
        grounder: Grounder,
        reacquire_interval_frames: int = 8,
    ) -> None:
        self.grounder = grounder
        self.reacquire_interval_frames = max(1, reacquire_interval_frames)
        self.tracker = MaskTracker()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vision-grounder")
        self.future: Future[Grounding] | None = None
        self.request_frame: np.ndarray | None = None
        self.request_timestamp_s: float | None = None
        self.request_frame_idx: int | None = None
        self.last_grounding_completed_s: float | None = None
        self.last_request_frame_idx = -self.reacquire_interval_frames
        self.last_error: str | None = None
        self.grounder_reported_absent = False
        self.status = "LOST"
        self.frame_idx = 0

    def _submit_grounding(self, frame: np.ndarray, timestamp_s: float, description: str) -> None:
        self.request_frame = frame.copy()
        self.request_timestamp_s = timestamp_s
        self.request_frame_idx = self.frame_idx
        self.last_request_frame_idx = self.frame_idx
        self.future = self.executor.submit(self.grounder.ground, self.request_frame, description)

    def _poll_grounding(
        self, frame: np.ndarray, timestamp_s: float
    ) -> TrackUpdate | None:
        self.grounder_reported_absent = False
        if self.future is None or not self.future.done():
            return None

        future = self.future
        source_frame = self.request_frame
        source_timestamp = self.request_timestamp_s
        source_frame_idx = self.request_frame_idx
        self.future = None
        self.request_frame = None
        self.request_timestamp_s = None
        self.request_frame_idx = None
        self.last_grounding_completed_s = time.monotonic()
        try:
            grounding = future.result()
        except GroundingError as exc:
            self.last_error = str(exc)
            return None

        self.last_error = None
        if not grounding.visible:
            self.grounder_reported_absent = True
            return None
        if grounding.bbox_norm is None or source_frame is None:
            return None
        initialized = self.tracker.initialize(
            source_frame,
            grounding.bbox_norm,
            source_timestamp if source_timestamp is not None else timestamp_s,
        )
        if initialized is None:
            return None
        if source_frame_idx == self.frame_idx:
            return initialized
        return self.tracker.update(frame, timestamp_s)

    def process_frame(
        self,
        frame: np.ndarray,
        timestamp: float,
        description: str,
    ) -> dict[str, Any]:
        """Process one BGR frame at a timestamp in seconds without waiting on grounding."""
        started = time.perf_counter()
        if (
            frame is None
            or frame.ndim != 3
            or frame.shape[2] != 3
            or frame.shape[0] == 0
            or frame.shape[1] == 0
        ):
            raise ValueError("process_frame expects a non-empty BGR image with three channels.")
        if not description.strip():
            raise ValueError("description must contain a plain-English target description.")
        if not math.isfinite(timestamp):
            raise ValueError("timestamp must be a finite number of seconds.")

        prior_status = self.status
        update = self._poll_grounding(frame, timestamp)
        if self.grounder_reported_absent:
            self.tracker.reset()
        elif update is None and self.tracker.active:
            update = self.tracker.update(frame, timestamp)

        if update is not None:
            self.status = "TRACKING"
        else:
            self.tracker.reset()
            self.status = "LOST"

        should_reacquire = self.status != "TRACKING" and (
            self.frame_idx == 0
            or prior_status == "TRACKING"
            or self.frame_idx - self.last_request_frame_idx >= self.reacquire_interval_frames
        )
        if self.future is None and should_reacquire:
            self._submit_grounding(frame, timestamp, description)
            if self.status != "TRACKING":
                self.status = "REACQUIRING"

        if (
            self.future is not None
            and self.status != "TRACKING"
            and self.frame_idx > 0
        ):
            self.status = "REACQUIRING"

        empty_geometry = extract_geometry(np.zeros(frame.shape[:2], dtype=np.uint8))
        geometry = update.geometry if update is not None and self.status == "TRACKING" else empty_geometry
        mask = update.mask if update is not None and self.status == "TRACKING" else np.zeros(
            frame.shape[:2], dtype=np.uint8
        )
        elapsed_ms = max(1e-6, (time.perf_counter() - started) * 1000.0)
        age_ms = (
            None
            if self.last_grounding_completed_s is None
            else max(0.0, (time.monotonic() - self.last_grounding_completed_s) * 1000.0)
        )
        record: dict[str, Any] = {
            "frame_idx": self.frame_idx,
            "timestamp_ms": int(round(timestamp * 1000.0)),
            "status": self.status,
            **geometry,
            "displacement_px": update.displacement_px if update is not None else [0.0, 0.0],
            "velocity_px_s": update.velocity_px_s if update is not None else [0.0, 0.0],
            "fps_instant": 1000.0 / elapsed_ms,
            "vlm_sync_age_ms": age_ms,
            "grounding_error": self.last_error,
            "mask": mask,
        }
        self.frame_idx += 1
        return record

    def close(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)
