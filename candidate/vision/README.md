# Level 3 Vision Pipeline

This independent pipeline accepts either a video file or a live camera/frame-directory input through the same `VisionPipeline.process_frame(frame, timestamp, description)` API. It runs semantic grounding asynchronously, propagates a cleaned binary mask locally, and derives geometry from that mask. It does not import or depend on the ATLAS-6R simulator.

## Install (Windows)

From the repository root, install the declared Python dependencies:

```powershell
py -m pip install -r candidate\vision\requirements.txt
```

The requirements use GUI-enabled `opencv-python`, which is needed for the `--display` preview. Do not install `opencv-python-headless` alongside it.

## Offline Verification

The test command uses synthetic 640×480 frames and a local mock grounder; it requires no API key or sample download:

```powershell
py candidate\vision\test_and_benchmark.py
```

It verifies mask geometry against the rasterized pixel ground truth, tests `TRACKING` → `LOST` → `REACQUIRING` → `TRACKING`, runs a CPU tracker benchmark with average and p95 latency, and creates:

- `candidate/vision/out/tracks.jsonl`
- `candidate/vision/out/annotated.mp4`

Use the mock runner manually with a clip whose target location is known and supply its normalized box:

```powershell
py candidate\vision\runner.py --prompt "the tilted red panel" --video C:\data\panel.mp4 --grounder-mode mock --mock-box "0.16,0.22,0.34,0.45"
```

## Live API Configuration

Copy `.env.example` to `.env` in this directory and set:

```dotenv
VISION_API_URL=https://your-openai-compatible-host/v1/chat/completions
VISION_API_KEY=your-key
VISION_MODEL=your-vision-model
VISION_GROUNDER_MODE=api
```

The adapter also accepts a Gemini `generateContent` URL (or Gemini API base URL). Credentials are read from the process environment or `.env`; do not commit real keys. A slow grounding request runs on a worker thread and never blocks `process_frame`.

## Run Inputs

Complete video:

```powershell
py candidate\vision\runner.py --prompt "the red mug near the left edge" --video C:\data\scene.mp4
```

Live webcam:

```powershell
py candidate\vision\runner.py --prompt "the person holding a backpack" --live camera:0 --display
```

For a local white-sheet check that does not use Gemini or require training data:

```powershell
py candidate\vision\runner.py --detect-white-sheet --live camera:0 --display
```

This uses brightness and rectangular-shape heuristics, so a large, bright rectangular object may also be reported as a sheet. A contrasting background and keeping the sheet fully in frame improve detection.

Live sequential image directory (use zero-padded filenames to preserve ordering):

```powershell
py candidate\vision\runner.py --prompt "the silver wrench" --live C:\data\frames --live-fps 30
```

Both modes write `tracks.jsonl` and `annotated.mp4` to `candidate/vision/out/` by default. Change the destination with `--out-dir`. Each JSONL row includes frame/timestamp, status, mask-derived centroid, bounding box, principal-axis angle, mask area, displacement/velocity, instantaneous processing FPS, and age of the last grounding response.

## Components

- `grounder.py`: OpenAI-compatible and Gemini REST adapters plus deterministic offline `MockGrounder`.
- `pipeline.py`: shared non-blocking `process_frame` API and status/re-acquisition lifecycle.
- `segmenter_tracker.py`: GrabCut initialization, sparse optical-flow mask propagation, appearance validation, morphological cleanup, connected-component selection, and mask geometry.
- `runner.py`: video, camera, or frame-directory CLI and annotated output writer.
- `test_and_benchmark.py`: synthetic accuracy, absence/re-acquisition, output generation, and CPU-rate verification.
