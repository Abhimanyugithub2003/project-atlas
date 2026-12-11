# Level 2 Efficiency Experiment

## Hypothesis and change

The Level 1 controller used `speedScale: 0.7` for joint-space transit and `speedScale: 0.5` for linear approach/release. The simulator permits values through 1.0, and motion duration is inversely related to speed scale. Raising both to 1.0 should lower simulated transit time without changing routes or collision geometry. `candidate/controller/missionController.js` now uses 1.0 for both motion types.

The pre-optimization baseline was saved first in `baseline_metrics.json` (two runs per scenario, seeds starting at 100). The comparison also used two runs per scenario with the same seed range.

## Results

| Scenario | Baseline mean sim time (s) | Optimized mean sim time (s) | Baseline joint movement (rad) | Optimized joint movement (rad) |
|---|---:|---:|---:|---:|
| baseline | 5.8959 | 4.3492 | 6.9315 | 6.9315 |
| obstacle_barrier | 8.0066 | 6.2321 | 10.2357 | 10.2357 |
| obstacle_pillar_shifted | 7.2059 | 5.5469 | 9.1930 | 9.1930 |
| obstacle_inner_block | 6.9939 | 5.3599 | 8.4639 | 8.4639 |
| efficiency_corridor | 7.0137 | 5.3916 | 8.7410 | 8.7410 |
| soak_test_fault | 8.7490 | 6.9665 | 10.4505 | 10.4505 |
| **Aggregate mean** | **7.3108** | **5.6410** | **9.0026** | **9.0026** |

Aggregate path length changed from 1.7404 m to 1.7403 m; average command count stayed 9.33. Simulated time improved by 22.84%. Both benchmark runs for each scenario passed (12/12 total), with zero collisions and zero constraint violations. Detailed before/after data is in `baseline_metrics.json` and the comparison run in `logs/benchmark_2026-12-11T06-39-38-418Z.json`.

## Trade-off and decision

Accepted trade-off: using the maximum allowed simulator speed reduces modeled motion time but leaves less modeled time for actuation/settling. This simulator does not model physical vibration or overshoot, so real hardware would need separate commissioning. There is no clearance trade-off in this experiment: the same dynamically planned joint paths, swept collision checks, and grasp/release checks remain in place. The optimization is retained because all six scenarios passed with zero collisions and violations.
