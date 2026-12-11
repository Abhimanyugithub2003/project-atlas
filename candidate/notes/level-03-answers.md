# Level 3 Engineering Answers

1. **Hybrid architecture and sampling rate**  
   The plain-English grounder runs in a single background worker at startup and after tracking is lost; `process_frame` only polls the future and never waits for the API. On a 640×480 CPU test, the 42-frame video run measured 81.9 FPS with 14.87 ms p95 `process_frame` latency; the warmed local tracking loop measured 87.1 FPS, 11.48 ms mean, and 13.50 ms p95.

2. **Mask image processing**  
   Grounding initializes GrabCut inside a bounded image region; morphological opening/closing and connected-component selection clean its binary mask. Sparse forward/backward optical flow, RANSAC motion checks, and HSV appearance comparison reject drift; centroid, tight box, area, normalized coordinates, and principal-axis angle are computed from the mask. A synthetic rotated polygon test matched raster pixel area and centroid exactly and PCA angle within `1e-8` degrees.

3. **Failure and re-acquisition handling**  
   The tracker reports `LOST` with `area_px = 0` when optical flow is unreliable, motion is implausible, appearance changes sharply, or grounding explicitly reports absence; it does not keep emitting a stale mask. Grounding is then retried asynchronously, and a valid new box initializes a fresh mask before local tracking resumes as `TRACKING`.

4. **Live API readiness**  
   Set `VISION_API_URL`, `VISION_API_KEY`, and `VISION_MODEL` in the process environment or `candidate/vision/.env`, then run `runner.py` with `--prompt` and either `--video` or `--live` (camera index or frame directory); no API key was needed for the offline tests. A visually ambiguous object or one with little contrast against its surroundings can still produce weak grounding or segmentation and may require a clearer description or a new acquisition frame.
