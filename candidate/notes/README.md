# Candidate Engineering Notes

After completing each level, save brief answers to `assessment/level-0X/QUESTIONNAIRE.md` here as:
- `level-01-answers.md` (Pick-and-Place, Obstacles & Real-World Faults)
- `level-02-answers.md` (The Black Box & Efficiency Challenge)
- `level-03-answers.md` (Independent Level 3 — Live Prompt-Driven Object Segmentation & Localization)

Commit these alongside `candidate/` and `assessment/results.json` on your named branch.

## Level 1 Workflow

1. Read `assessment/level-01/TASK.md` and `docs/API_AND_ROBOT.md` for the requirements and tool API.
2. Implement the mission controller in `candidate/controller/missionController.js` (JavaScript) or `candidate/controller/mission_controller.py` (Python). Keep scenario positions and obstacle layouts dynamic; do not edit `packages/` or `scenarios/public/`.
3. Run each public scenario from the repository root. In Windows PowerShell, use `npm.cmd` if `npm` is blocked by the script execution policy:
   ```powershell
   npm.cmd run sim -- --scenario baseline --seed 42
   npm.cmd run sim -- --scenario obstacle_barrier --seed 42
   npm.cmd run sim -- --scenario obstacle_pillar_shifted --seed 42
   npm.cmd run sim -- --scenario obstacle_inner_block --seed 42
   npm.cmd run sim -- --scenario soak_test_fault --seed 77
   ```
4. Add a custom scenario JSON under `candidate/experiments/` and run it by file path, for example:
   ```powershell
   npm.cmd run sim -- --scenario .\candidate\experiments\custom_offset_column.json --seed 42
   ```
5. Run the repository tests and Level 1 validator:
   ```powershell
   npm.cmd test
   npm.cmd run validate -- --level 1
   ```
   Confirm `Result : PASS` and that all scenario checks pass. The validator saves the result to `assessment/results.json` and unlocks Level 2.
6. Save questionnaire answers as `candidate/notes/level-01-answers.md`, then commit `candidate/` and `assessment/results.json` on your named branch and push it.

## Level 2 Workflow and Results

1. Read `assessment/level-02/TASK.md` and all seven records in `assessment/level-02/shift-records/`. Verify claims against the simulator/source instead of copying the log conclusions.
2. Before optimizing, capture a baseline for all six scenarios (two runs each):
   ```powershell
   npm.cmd run benchmark -- --scenario baseline,obstacle_barrier,obstacle_pillar_shifted,obstacle_inner_block,efficiency_corridor,soak_test_fault --runs 2 --save-baseline
   ```
   The saved `candidate/experiments/baseline_metrics.json` recorded 12/12 passes, 7.3108 s average simulated time, 9.0026 rad joint movement, 1.7404 m path length, 9.33 commands, and zero collisions/violations.
3. Build the persistent handover in `candidate/black-box/`. This solution uses `handover.md` to separate verified facts from outdated or contradicted claims, cite the source records/code, and tell the next engineer what to do. Important corrections: MC-412 raised the central barrier from 0.28 m to 0.42 m; the speedScale maximum is 1.0 (not 0.80); REC-06 identifies the first failed grasp as `GRIPPER_SLIP_FAULT`, not an IK failure.
4. The optimization hypothesis was that using the maximum allowed `speedScale` would reduce motion time without changing routes or collision checks. In `candidate/controller/missionController.js`, joint transit changed from 0.7 to 1.0 and linear moves from 0.5 to 1.0. Compare with the saved baseline:
   ```powershell
   npm.cmd run benchmark -- --scenario baseline,obstacle_barrier,obstacle_pillar_shifted,obstacle_inner_block,efficiency_corridor,soak_test_fault --runs 2 --compare-baseline
   ```
   Result: 12/12 passes; average simulated time fell to 5.6410 s (-22.84%). Joint movement was 9.0026 rad, path length 1.7403 m, command count 9.33, with zero collisions/violations. The simulator does not model real-arm vibration or overshoot, so hardware would need separate commissioning.
5. Run the tests and validator:
   ```powershell
   npm.cmd test
   npm.cmd run validate -- --level 2
   ```
   Confirm all six scenarios and both Black Box checks pass. The validator saves the Level 2 record to `assessment/results.json`.
6. Save answers to `candidate/notes/level-02-answers.md`, commit `candidate/` and `assessment/results.json` on your named branch, and push it. Level 2 is locally validated; commit and push remain the submission steps.

## Level 3 Workflow (Independent Computer Vision)

1. Read `assessment/level-03/TASK.md` and `assessment/level-03/QUESTIONNAIRE.md`. This is a separate vision task under `candidate/vision/`; it does not use the robot simulator or its browser dashboard. There is no `npm run validate -- --level 3` command.
2. From the repository root, install the Python dependencies:
   ```powershell
   py -3.13 -m pip install -r .\candidate\vision\requirements.txt
   ```
3. Run the offline suite. It creates a synthetic sample, checks geometry and loss/re-acquisition, benchmarks the CPU tracker, and writes the annotated video and track data without requiring an API key:
   ```powershell
   py -3.13 .\candidate\vision\test_and_benchmark.py
   Start-Process .\candidate\vision\out\annotated.mp4
   ```
   Confirm all tests pass and the 640×480 CPU benchmark sustains at least 15 FPS. The generated outputs are `candidate/vision/out/annotated.mp4` and `candidate/vision/out/tracks.jsonl`.
4. To detect a large white sheet from a webcam without an API key or training data, run the local brightness-and-shape detector:
   ```powershell
   py -3.13 .\candidate\vision\runner.py --detect-white-sheet --live camera:0 --display
   ```
   It displays `WHITE SHEET DETECTED` when tracking a likely sheet; other large, bright rectangles can also match.
5. To process a real video with plain-English grounding, copy `candidate/vision/.env.example` to `candidate/vision/.env` and set `VISION_API_URL`, `VISION_API_KEY`, `VISION_MODEL`, and `VISION_GROUNDER_MODE=api`. Never commit the real `.env` or API key. Use a video file that actually exists on your computer:
   ```powershell
   $video = "C:\path\to\your-existing-video.mp4" # Replace with the real file path
   Test-Path $video # Must return True
   py -3.13 .\candidate\vision\runner.py --prompt "the red mug near the left edge" --video "$video"
   Start-Process .\candidate\vision\out\annotated.mp4
   ```
   The runner also accepts `--live camera:0 --display` for a webcam or `--live C:\path\to\frames --live-fps 30` for an image-frame directory. Real prompt-based detection requires valid API settings; mock mode is only for a known normalized target box.
6. Review the JSONL records for per-frame status, mask-derived geometry, movement, FPS, and grounding age. Save questionnaire answers to `candidate/notes/level-03-answers.md`.
7. Commit `candidate/vision/` and `candidate/notes/level-03-answers.md` on your named branch and push it before the live evaluation. The evaluator supplies an API key if needed, a plain-English prompt, and an unseen video or live frame stream.