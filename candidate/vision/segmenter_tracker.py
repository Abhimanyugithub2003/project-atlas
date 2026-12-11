"""Fast mask propagation, temporal validation, and mask-derived geometry."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TypedDict

import cv2
import numpy as np


class Geometry(TypedDict):
    centroid_px: list[float] | None
    centroid_norm: list[float] | None
    bbox: list[int]
    orientation_deg: float | None
    area_px: int
    area_pct: float


def extract_geometry(mask: np.ndarray) -> Geometry:
    """Calculate spatial measurements directly from a cleaned binary mask."""
    binary = (mask > 0).astype(np.uint8)
    height, width = binary.shape[:2]
    ys, xs = np.nonzero(binary)
    if xs.size == 0:
        return {
            "centroid_px": None,
            "centroid_norm": None,
            "bbox": [0, 0, 0, 0],
            "orientation_deg": None,
            "area_px": 0,
            "area_pct": 0.0,
        }

    cx = float(xs.mean())
    cy = float(ys.mean())
    dx = xs.astype(np.float64) - cx
    dy = ys.astype(np.float64) - cy
    mu20 = float(np.mean(dx * dx))
    mu02 = float(np.mean(dy * dy))
    mu11 = float(np.mean(dx * dy))
    angle = 0.5 * math.atan2(2.0 * mu11, mu20 - mu02)
    area = int(xs.size)
    return {
        "centroid_px": [cx, cy],
        "centroid_norm": [cx / width, cy / height],
        "bbox": [
            int(xs.min()),
            int(ys.min()),
            int(xs.max() - xs.min() + 1),
            int(ys.max() - ys.min() + 1),
        ],
        "orientation_deg": float(math.degrees(angle)),
        "area_px": area,
        "area_pct": float(100.0 * area / (width * height)),
    }


def clean_mask(mask: np.ndarray, predicted_mask: np.ndarray | None = None) -> np.ndarray:
    binary = (mask > 0).astype(np.uint8) * 255
    kernel_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    kernel_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel_open)
    binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel_close)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    if count <= 1:
        return np.zeros_like(binary)

    best_label = 0
    best_score = -1.0
    for label in range(1, count):
        area = int(stats[label, cv2.CC_STAT_AREA])
        if area < 8:
            continue
        if predicted_mask is None:
            score = float(area)
        else:
            overlap = int(np.count_nonzero((labels == label) & (predicted_mask > 0)))
            score = overlap * 1000.0 + area
        if score > best_score:
            best_score = score
            best_label = label
    if best_label == 0:
        return np.zeros_like(binary)
    return (labels == best_label).astype(np.uint8) * 255


def _color_histogram(frame: np.ndarray, mask: np.ndarray) -> np.ndarray | None:
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1, 2], mask, [12, 12, 12], [0, 180, 0, 256, 0, 256])
    if hist is None or float(hist.sum()) <= 0:
        return None
    cv2.normalize(hist, hist, alpha=1.0, beta=0.0, norm_type=cv2.NORM_L1)
    return hist


@dataclass
class TrackUpdate:
    mask: np.ndarray
    geometry: Geometry
    displacement_px: list[float]
    velocity_px_s: list[float]
    confidence: float


class MaskTracker:
    def __init__(self, min_area_px: int = 20) -> None:
        self.min_area_px = min_area_px
        self.mask: np.ndarray | None = None
        self.gray: np.ndarray | None = None
        self.histogram: np.ndarray | None = None
        self.timestamp_s: float | None = None
        self.geometry: Geometry | None = None

    @property
    def active(self) -> bool:
        return self.mask is not None and self.gray is not None

    @staticmethod
    def _box_pixels(
        bbox_norm: tuple[float, float, float, float], width: int, height: int
    ) -> tuple[int, int, int, int]:
        x, y, box_width, box_height = bbox_norm
        px = max(0, min(width - 1, int(round(x * width))))
        py = max(0, min(height - 1, int(round(y * height))))
        pw = max(1, min(width - px, int(round(box_width * width))))
        ph = max(1, min(height - py, int(round(box_height * height))))
        return px, py, pw, ph

    def initialize(
        self,
        frame: np.ndarray,
        bbox_norm: tuple[float, float, float, float],
        timestamp_s: float,
    ) -> TrackUpdate | None:
        height, width = frame.shape[:2]
        x, y, box_width, box_height = self._box_pixels(bbox_norm, width, height)
        if box_width < 4 or box_height < 4:
            return None

        pad = max(8, int(min(box_width, box_height) * 0.15))
        left, top = max(0, x - pad), max(0, y - pad)
        right, bottom = min(width, x + box_width + pad), min(height, y + box_height + pad)
        context_mask = np.full((bottom - top, right - left), 255, dtype=np.uint8)
        context_mask[
            y - top : y + box_height - top,
            x - left : x + box_width - left,
        ] = 0
        roi_mask = np.full((box_height, box_width), 255, dtype=np.uint8)
        roi_histogram = _color_histogram(frame[y : y + box_height, x : x + box_width], roi_mask)
        context_histogram = _color_histogram(frame[top:bottom, left:right], context_mask)
        if roi_histogram is None or context_histogram is None:
            return None
        contrast = float(
            cv2.compareHist(roi_histogram, context_histogram, cv2.HISTCMP_BHATTACHARYYA)
        )
        if not math.isfinite(contrast) or contrast < 0.015:
            return None

        gc_image = frame[top:bottom, left:right]
        gc_mask = np.zeros(gc_image.shape[:2], dtype=np.uint8)
        bg_model = np.zeros((1, 65), dtype=np.float64)
        fg_model = np.zeros((1, 65), dtype=np.float64)
        rect = (x - left, y - top, box_width, box_height)
        try:
            cv2.grabCut(
                gc_image,
                gc_mask,
                rect,
                bg_model,
                fg_model,
                2,
                cv2.GC_INIT_WITH_RECT,
            )
        except cv2.error:
            return None
        foreground = np.where(
            (gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD), 255, 0
        ).astype(np.uint8)
        region = np.zeros_like(gc_mask)
        region[
            y - top : y + box_height - top,
            x - left : x + box_width - left,
        ] = 255
        foreground = cv2.bitwise_and(foreground, region)
        full_foreground = np.zeros((height, width), dtype=np.uint8)
        full_foreground[top:bottom, left:right] = foreground
        foreground = full_foreground
        foreground = clean_mask(foreground)
        geometry = extract_geometry(foreground)
        area = int(geometry["area_px"])
        if area < self.min_area_px or area > int(width * height * 0.8):
            return None

        histogram = _color_histogram(frame, foreground)
        if histogram is None:
            return None
        self.mask = foreground
        self.gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        self.histogram = histogram
        self.timestamp_s = timestamp_s
        self.geometry = geometry
        return TrackUpdate(foreground, geometry, [0.0, 0.0], [0.0, 0.0], 1.0)

    def reset(self) -> None:
        self.mask = None
        self.gray = None
        self.histogram = None
        self.timestamp_s = None
        self.geometry = None

    def update(self, frame: np.ndarray, timestamp_s: float) -> TrackUpdate | None:
        if not self.active or self.mask is None or self.gray is None or self.histogram is None:
            return None
        if self.mask.shape != frame.shape[:2]:
            return None
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        points = cv2.goodFeaturesToTrack(
            self.gray,
            maxCorners=100,
            qualityLevel=0.01,
            minDistance=4,
            mask=self.mask,
            blockSize=5,
        )
        if points is None or len(points) < 3:
            return None

        next_points, forward_status, _ = cv2.calcOpticalFlowPyrLK(
            self.gray,
            gray,
            points,
            np.empty_like(points),
            winSize=(21, 21),
            maxLevel=3,
        )
        if next_points is None or forward_status is None:
            return None
        back_points, backward_status, _ = cv2.calcOpticalFlowPyrLK(
            gray,
            self.gray,
            next_points,
            np.empty_like(next_points),
            winSize=(21, 21),
            maxLevel=3,
        )
        if back_points is None or backward_status is None:
            return None

        old_xy = points.reshape(-1, 2)
        new_xy = next_points.reshape(-1, 2)
        back_xy = back_points.reshape(-1, 2)
        fb_error = np.linalg.norm(old_xy - back_xy, axis=1)
        valid = (
            (forward_status.reshape(-1) > 0)
            & (backward_status.reshape(-1) > 0)
            & (fb_error < 1.5)
        )
        old_good = old_xy[valid]
        new_good = new_xy[valid]
        if len(old_good) < 3:
            return None

        transform, inliers = cv2.estimateAffinePartial2D(
            old_good,
            new_good,
            method=cv2.RANSAC,
            ransacReprojThreshold=3.0,
            maxIters=100,
            confidence=0.95,
        )
        if transform is None or not np.isfinite(transform).all():
            return None
        scale = math.hypot(float(transform[0, 0]), float(transform[1, 0]))
        translation = [float(transform[0, 2]), float(transform[1, 2])]
        frame_diagonal = math.hypot(frame.shape[1], frame.shape[0])
        if not 0.7 <= scale <= 1.4 or math.hypot(*translation) > frame_diagonal * 0.25:
            return None

        warped = cv2.warpAffine(
            self.mask,
            transform,
            (frame.shape[1], frame.shape[0]),
            flags=cv2.INTER_NEAREST,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0,
        )
        warped = clean_mask(warped, predicted_mask=warped)
        geometry = extract_geometry(warped)
        area = int(geometry["area_px"])
        if area < self.min_area_px or area > int(frame.shape[0] * frame.shape[1] * 0.8):
            return None

        current_hist = _color_histogram(frame, warped)
        if current_hist is None:
            return None
        color_distance = float(
            cv2.compareHist(self.histogram, current_hist, cv2.HISTCMP_BHATTACHARYYA)
        )
        if not math.isfinite(color_distance) or color_distance > 0.78:
            return None

        previous_center = self.geometry.get("centroid_px") if self.geometry else None
        current_center = geometry.get("centroid_px")
        if previous_center is None or current_center is None:
            return None
        displacement = [
            float(current_center[0] - previous_center[0]),
            float(current_center[1] - previous_center[1]),
        ]
        previous_timestamp = self.timestamp_s if self.timestamp_s is not None else timestamp_s
        dt = max(1e-6, timestamp_s - previous_timestamp)
        velocity = [displacement[0] / dt, displacement[1] / dt]
        inlier_ratio = float(np.mean(inliers)) if inliers is not None else 0.0
        confidence = max(0.0, min(1.0, inlier_ratio * (1.0 - color_distance)))

        self.mask = warped
        self.gray = gray
        self.timestamp_s = timestamp_s
        self.geometry = geometry
        self.histogram = cv2.addWeighted(self.histogram, 0.95, current_hist, 0.05, 0)
        return TrackUpdate(warped, geometry, displacement, velocity, confidence)
