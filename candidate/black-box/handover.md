# ATLAS-6R Shift Handover

Updated: 2026-12-11. This handover is grounded in the shift records and current simulator source; treat the records' superseded claims as historical, not operational guidance.

## Verified operating facts

- **Current barrier:** the central partition was upgraded from 0.28 m to 0.42 m. The 0.36 m TCP clearance from Shift Alpha is obsolete; do not assume that a single fixed TCP height clears every obstacle. Check the complete arm and carried-object path against the live environment. Sources: `assessment/level-02/shift-records/04_maintenance_change_order.txt` (MC-412); `scenarios/public/obstacle_barrier.json`; `packages/collision-engine/index.js`.
- **Carried object clearance:** the module is 0.07 × 0.07 × 0.08 m, so its vertical half-height is 0.04 m. Swept checks include its oriented bounding box as well as robot links and gripper. Choose clearance from the actual obstacle geometry and check the swept path; TCP-only clearance is insufficient. Sources: `assessment/level-02/shift-records/01_shift_alpha_log.md`; `packages/collision-engine/index.js`.
- **Speed limit:** allowed `speedScale` is 0.05–1.0. REC-02 correctly records that 1.2 fails, but its 0.80 maximum recommendation is unsupported. Source: `assessment/level-02/shift-records/02_experiment_speed_cap.json` (REC-02); `packages/robot-model/index.js`; `packages/simulation-engine/index.js`.
- **IK branch continuity:** IK candidates are sorted by weighted joint-space distance from `seedJoints`. Pass the current/previous joints as the seed to avoid unnecessary branch changes and wrist motion. Sources: `assessment/level-02/shift-records/03_experiment_ik_flip.md` (REC-03); `packages/kinematics/index.js`; `packages/robot-tools/index.js`.
- **Grasp and sensor uncertainty:** the grasp envelope is 32 mm XY and 28 mm Z. Object readings can have bounded noise while the object is unheld; use the measured position directly and do not add another XY offset. Sources: `assessment/level-02/shift-records/04_maintenance_change_order.txt` (MC-412); `packages/robot-model/index.js`; `packages/simulation-engine/index.js`.
- **Slip diagnosis and recovery:** REC-06 records `GRIPPER_SLIP_FAULT` on attempt 1 at 9.4 mm XY error, followed by open and a successful second close. This was a transient gripper fault, not evidence of an IK defect. Inspect the gripper after closing, open on a slip, and retry at the measured grasp pose. Sources: `assessment/level-02/shift-records/06_raw_fault_trace.json` (REC-06); `packages/simulation-engine/index.js`; `candidate/controller/missionController.js`.
- **Release:** release more than 45 mm above the supporting surface produces `UNSAFE_DROP_HEIGHT`; descend to the destination center before opening. Sources: `assessment/level-02/shift-records/01_shift_alpha_log.md`; `packages/simulation-engine/index.js`.

## Outdated or incorrect claims

| Historical claim | Current status and evidence |
|---|---|
| Shift Alpha: 0.28 m barrier and TCP z=0.36 m always clears it. | **Outdated.** MC-412 raised the central barrier to 0.42 m. Verify each route with swept collision checks, including the carried box. See MC-412, `scenarios/public/obstacle_barrier.json`, and `packages/collision-engine/index.js`. |
| REC-02 / Shift Beta: never exceed speedScale 0.80. | **Incorrect limit.** 1.2 is rejected, but the source-defined maximum is 1.0. The evidence supports using no more than 1.0, not an 0.80 cap. See REC-02 and `packages/robot-model/index.js`. |
| Shift Beta: the first failed grasp proves IK is inaccurate; rewrite the IK solver. | **Contradicted by the trace.** REC-06 says the command returned `GRIPPER_SLIP_FAULT` at 9.4 mm XY, within the 32 mm grasp radius; opening and retrying succeeded. Do not edit the protected IK or simulator packages to mask this fault. See REC-06 and `packages/simulation-engine/index.js`. |
| REC-07: slip retry, noisy placement tolerance, and four-condition obstacle/noise/fault behavior are unverified. | **Superseded for this candidate.** The current controller checks grasp state, retries a slip, uses measured coordinates without extra XY bias, and replans with the carried-object collision model. The public soak test and `efficiency_corridor` benchmark verify the tested cases; unseen layouts still require collision checks. See REC-07, `candidate/controller/missionController.js`, and `assessment/results.json`. |

## Current project state

- The Level 1 controller is `candidate/controller/missionController.js`; it uses dynamic environment data, seeded IK, swept collision checks, grasp inspection, slip recovery, and a final release/status check.
- Level 1 is validated in `assessment/results.json`. The Level 2 baseline, captured before optimization, is `candidate/experiments/baseline_metrics.json`: 12/12 runs passed; average sim time 7.3108 s, joint movement 9.0026 rad, path length 1.7404 m, and 9.33 commands; zero collisions and violations.
- **Measured optimization:** the saved pre-change baseline used speedScale 0.7 for joint transit and 0.5 for linear moves. The candidate now uses 1.0 for both; swept collision logic, waypoint paths, grasp/release handling, and command count are unchanged. Across 12 runs the mean simulated time fell from 7.3108 s to 5.6410 s (-22.84%); joint movement stayed at 9.0026 rad and path length changed from 1.7404 m to 1.7403 m. All 12 runs passed with zero collisions and violations. Full measurements are in `candidate/experiments/OPTIMIZATION_NOTES.md`.
- **Trade-off:** the simulator models shorter motion time at higher speed but does not model real-arm vibration, overshoot, or additional settling needs. No geometric-clearance trade-off was introduced; real-cell deployment still requires hardware commissioning.
- Level 2 validation has passed; the result and Black Box checks are recorded in `assessment/results.json`.
- Relevant constraints: never modify `packages/` or public scenario files; do not exceed speedScale 1.0; retain fault handling and collision checking; Level 2 also needs a measured optimization note and `candidate/notes/level-02-answers.md`.

## Next actions for the engineer

1. Commit the Level 2 candidate work and `assessment/results.json` on the named branch, then push it.
2. Proceed to the independent vision task in `assessment/level-03/TASK.md`; Level 3 has no local validator.
