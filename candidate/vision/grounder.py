"""Environment-configured, asynchronous-ready image grounding adapters."""

from __future__ import annotations

import base64
import json
import math
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np


class GroundingError(RuntimeError):
    """Raised when a configured grounding service cannot return a valid result."""


@dataclass(frozen=True)
class Grounding:
    visible: bool
    bbox_norm: tuple[float, float, float, float] | None
    label: str
    confidence: float


def _parse_grounding(text: str) -> Grounding:
    try:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end < start:
            raise ValueError("No JSON object in response.")
        payload = json.loads(text[start : end + 1])
    except (json.JSONDecodeError, ValueError) as exc:
        raise GroundingError(f"Grounder response was not valid JSON: {exc}") from exc

    if not isinstance(payload, dict):
        raise GroundingError("Grounder JSON response must be an object.")
    visible_value = payload.get("visible", True)
    if not isinstance(visible_value, bool):
        raise GroundingError("Grounder JSON field 'visible' must be a boolean.")
    visible = visible_value
    label = str(payload.get("label", "target"))
    try:
        confidence = float(payload.get("confidence", 0.0))
    except (TypeError, ValueError) as exc:
        raise GroundingError("Grounder JSON field 'confidence' must be numeric.") from exc
    if not np.isfinite(confidence):
        raise GroundingError("Grounder JSON field 'confidence' must be finite.")
    confidence = max(0.0, min(1.0, confidence))
    box = payload.get("bbox_norm")
    if not visible:
        return Grounding(False, None, label, confidence)
    if not isinstance(box, list) or len(box) != 4:
        raise GroundingError("Grounder JSON must include bbox_norm: [x, y, width, height].")
    try:
        x, y, width, height = (float(value) for value in box)
    except (TypeError, ValueError) as exc:
        raise GroundingError("Grounder bbox_norm must contain four numeric values.") from exc
    if not all(np.isfinite(value) for value in (x, y, width, height)):
        raise GroundingError("Grounder returned non-finite box coordinates.")
    if width <= 0 or height <= 0 or x < 0 or y < 0 or x + width > 1.001 or y + height > 1.001:
        raise GroundingError("Grounder bbox_norm must be a positive box inside the normalized image.")
    return Grounding(True, (x, y, width, height), label, confidence)


class VisionGrounder:
    """Call OpenAI-compatible chat-completions or Gemini REST without blocking callers."""

    def __init__(self, timeout_s: float = 15.0) -> None:
        if not math.isfinite(timeout_s) or timeout_s <= 0:
            raise ValueError("timeout_s must be a finite positive number.")
        self.api_url = os.getenv("VISION_API_URL", "").strip()
        self.api_key = os.getenv("VISION_API_KEY", "").strip()
        self.model = os.getenv("VISION_MODEL", "").strip()
        self.timeout_s = timeout_s

    @staticmethod
    def _jpeg_data_url(frame: np.ndarray) -> str:
        ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok:
            raise GroundingError("Could not encode frame for visual grounding.")
        b64 = base64.b64encode(encoded.tobytes()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"

    def _request_payload(self, frame: np.ndarray, description: str) -> tuple[str, dict[str, Any], dict[str, str]]:
        if not self.api_url or not self.api_key or not self.model:
            raise GroundingError(
                "API grounding requires VISION_API_URL, VISION_API_KEY, and VISION_MODEL."
            )
        try:
            api_parts = urllib.parse.urlsplit(self.api_url)
        except ValueError as exc:
            raise GroundingError("VISION_API_URL is not a valid absolute URL.") from exc
        if api_parts.scheme not in {"http", "https"} or not api_parts.netloc:
            raise GroundingError("VISION_API_URL must be an absolute HTTP or HTTPS URL.")
        prompt = (
            "Locate the object described below in this image. If it is not visibly present, "
            'return exactly a JSON object with visible=false, label, and confidence. Otherwise '
            'return JSON with visible=true, label, confidence, and bbox_norm as [x,y,width,height] '
            "normalized to [0,1]. Use the tightest box around the described object, not the whole scene. "
            "Do not infer an object that is occluded or absent. Description: "
            f"{description}"
        )
        image_url = self._jpeg_data_url(frame)
        if "generativelanguage.googleapis.com" in self.api_url.lower():
            path = api_parts.path.rstrip("/")
            if ":generateContent" not in path:
                path = f"{path}/models/{urllib.parse.quote(self.model, safe='')}:generateContent"
            query = urllib.parse.parse_qsl(api_parts.query, keep_blank_values=True)
            if not any(key == "key" for key, _ in query):
                query.append(("key", self.api_key))
            endpoint = urllib.parse.urlunsplit(
                (
                    api_parts.scheme,
                    api_parts.netloc,
                    path,
                    urllib.parse.urlencode(query),
                    api_parts.fragment,
                )
            )
            encoded_image = image_url.split(",", 1)[1]
            body = {
                "contents": [{
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": "image/jpeg", "data": encoded_image}},
                    ]
                }],
                "generationConfig": {"responseMimeType": "application/json"},
            }
            return endpoint, body, {"Content-Type": "application/json"}

        body = {
            "model": self.model,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": image_url}},
                ],
            }],
            "response_format": {"type": "json_object"},
        }
        return self.api_url, body, {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }

    def ground(self, frame: np.ndarray, description: str) -> Grounding:
        endpoint, body, headers = self._request_payload(frame, description)
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise GroundingError(
                f"Grounding request failed ({type(exc).__name__}); check the endpoint, credentials, and network."
            ) from exc

        try:
            if "generativelanguage.googleapis.com" in endpoint.lower():
                text = payload["candidates"][0]["content"]["parts"][0]["text"]
            else:
                content = payload["choices"][0]["message"]["content"]
                if isinstance(content, list):
                    text = "".join(
                        part.get("text", "") for part in content if isinstance(part, dict)
                    )
                else:
                    text = str(content)
        except (KeyError, IndexError, TypeError) as exc:
            raise GroundingError("Grounding API response did not contain a text result.") from exc
        return _parse_grounding(text)


class MockGrounder:
    """Offline deterministic adapter for synthetic clips and local pipeline testing."""

    def __init__(self, bbox_norm: tuple[float, float, float, float]) -> None:
        if len(bbox_norm) != 4:
            raise GroundingError("Mock grounding box must contain four normalized coordinates.")
        x, y, width, height = bbox_norm
        if (
            not all(np.isfinite(value) for value in bbox_norm)
            or x < 0
            or y < 0
            or width <= 0
            or height <= 0
            or x + width > 1
            or y + height > 1
        ):
            raise GroundingError("Mock grounding box must be a finite positive box inside the normalized image.")
        self.bbox_norm = bbox_norm

    def ground(self, frame: np.ndarray, description: str) -> Grounding:
        if frame.size == 0:
            raise GroundingError("Cannot ground an empty frame.")
        return Grounding(True, self.bbox_norm, description, 1.0)


class WhiteSheetGrounder:
    """Local color-and-shape detector for a large white sheet; no API or training required."""

    def ground(self, frame: np.ndarray, description: str) -> Grounding:
        if frame is None or frame.size == 0 or frame.ndim != 3 or frame.shape[2] != 3:
            raise GroundingError("Cannot detect a white sheet in an empty or invalid frame.")

        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        lower = np.array((0, 0, 170), dtype=np.uint8)
        upper = np.array((180, 90, 255), dtype=np.uint8)
        mask = cv2.inRange(hsv, lower, upper)
        close_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, close_kernel, iterations=2)
        open_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, open_kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        height, width = frame.shape[:2]
        frame_area = float(width * height)
        candidates: list[tuple[float, tuple[int, int, int, int]]] = []
        for contour in contours:
            contour_area = float(cv2.contourArea(contour))
            if contour_area < frame_area * 0.035 or contour_area > frame_area * 0.95:
                continue

            x, y, box_width, box_height = cv2.boundingRect(contour)
            short_side, long_side = sorted((box_width, box_height))
            aspect_ratio = short_side / long_side
            if aspect_ratio < 0.35:
                continue

            rectangle_area = float(box_width * box_height)
            if contour_area / rectangle_area < 0.35:
                continue
            candidates.append((contour_area, (x, y, box_width, box_height)))

        if not candidates:
            return Grounding(False, None, "white sheet", 0.0)

        _, (x, y, box_width, box_height) = max(candidates, key=lambda item: item[0])
        bbox_norm = (
            x / width,
            y / height,
            box_width / width,
            box_height / height,
        )
        return Grounding(True, bbox_norm, "white sheet", 1.0)


def create_grounder(mock_box: tuple[float, float, float, float] | None = None) -> VisionGrounder | MockGrounder:
    mode = os.getenv("VISION_GROUNDER_MODE", "api").strip().lower()
    if mode == "mock":
        if mock_box is None:
            raw = os.getenv("VISION_MOCK_BOX", "0.15,0.25,0.30,0.40")
            try:
                values = [float(part.strip()) for part in raw.split(",")]
            except ValueError as exc:
                raise GroundingError("VISION_MOCK_BOX must be four comma-separated normalized numbers.") from exc
            if len(values) != 4:
                raise GroundingError("VISION_MOCK_BOX must contain four comma-separated normalized numbers.")
            mock_box = (values[0], values[1], values[2], values[3])
        elif len(mock_box) != 4:
            raise GroundingError("Mock grounding box must contain four normalized coordinates.")
        return MockGrounder(mock_box)
    if mode != "api":
        raise GroundingError("VISION_GROUNDER_MODE must be 'api' or 'mock'.")
    return VisionGrounder()
