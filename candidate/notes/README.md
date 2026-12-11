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