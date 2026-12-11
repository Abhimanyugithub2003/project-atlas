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