# PROJECT ATLAS — Autonomous Robotics & Live Vision Challenge

A **3-level, 180-minute engineering assessment** combining industrial robotics simulation (**Levels 1–2**, ATLAS-6R 6-axis robot arm) with an **independent Computer Vision challenge** (**Level 3**, live prompt-driven object segmentation & localization).

---

## Start Here (5 Minutes)

1. **Fork this repo** (click **Fork** at the top right of GitHub) and clone **your fork**:
   ```bash
   git clone https://github.com/<your-username>/project-atlas.git
   cd project-atlas
   ```
2. **Create a branch with your own name BEFORE writing any code:**
   ```bash
   git checkout -b <your-name>
   ```
   *(Example: `git checkout -b aarav-sharma`. Do all your work and submit only from this branch — do **not** push to `main` and do **not** open a Pull Request to the upstream repo.)*
3. **Install & launch the 3D simulator** (for Levels 1–2; requires **Node.js >= 20**, CPU-only, no GPU needed):
   ```bash
   npm install
   npm run diagnostic       # JS 1-move example (or `npm run diagnostic:py` for Python)
   npm run dev              # Opens 3D workcell at http://localhost:5173
   ```
4. **Open your first task:** [`assessment/level-01/TASK.md`](./assessment/level-01/TASK.md).
5. **Write your ATLAS-6R controller in Python or JavaScript inside `candidate/`**, test with `npm run sim -- --scenario baseline --seed 42`, then run `npm run validate -- --level 1` to save your pass result and unlock `assessment/level-02/TASK.md`.
6. **Level 3 (Independent Computer Vision Task):** [`assessment/level-03/TASK.md`](./assessment/level-03/TASK.md) is open immediately with **no local validator** — build your solution inside `candidate/vision/` for live evaluation with an unseen video/frame stream, plain-English prompt, and evaluator-provided API key.

---

## Python & JavaScript — Equal First-Class Support

For **Levels 1–2**, both **Python** and **JavaScript** (as well as C++, Go, Rust, etc.) run against the exact same deterministic simulator and Three.js 3D viewer via [`candidate/atlas.config.json`](./candidate/atlas.config.json):

- **Python (zero extra packages needed for Levels 1–2):** Set `"mode": "command"` in `candidate/atlas.config.json`, edit [`candidate/controller/mission_controller.py`](./candidate/controller/mission_controller.py), and import `AtlasClient` from [`sdk/python/atlas_client.py`](./sdk/python/atlas_client.py).
  - *Windows note:* If `python --version` does not work in your terminal, change `"python ..."` to `"py ..."` in `candidate/atlas.config.json` (and make sure Python 3 is installed).
- **JavaScript (default config):** Keep `"mode": "js-module"` in `candidate/atlas.config.json` and edit [`candidate/controller/missionController.js`](./candidate/controller/missionController.js).
- **Other languages (C++ / Go / Rust / Java):** Set `"mode": "command"` and call `POST ${ATLAS_SIM_URL}/tool` (documented in [`docs/API_AND_ROBOT.md`](./docs/API_AND_ROBOT.md)).

For **Level 3 (Independent CV Task)**, use Python (recommended, e.g., OpenCV/NumPy/ONNX) or any language inside [`candidate/vision/`](./candidate/vision/).

---

## Quick Map — Where Everything Lives

| Folder / File | What It Is |
|---|---|
| **[`assessment/level-01/TASK.md`](./assessment/level-01/TASK.md)** | **Level 1 (open):** Pick-and-place, dynamic 3D obstacles, sensor noise & gripper slip recovery. |
| **[`assessment/level-02/`](./assessment/level-02/)** | **Level 2 (unlocks after Level 1):** Shift Handover Black Box & Efficiency Optimization. |
| **[`assessment/level-03/TASK.md`](./assessment/level-03/TASK.md)** | **Level 3 (open, independent — no validator):** Live prompt-driven object segmentation & localization (CV). |
| **[`candidate/controller/`](./candidate/controller/)** | Write your Levels 1–2 robot controller here (`mission_controller.py` or `missionController.js`). |
| **[`candidate/black-box/`](./candidate/black-box/)** | Write your Level 2 persistent shift handover here. |
| **[`candidate/vision/`](./candidate/vision/)** | Write your independent Level 3 computer vision pipeline here. |
| **[`candidate/notes/`](./candidate/notes/)** | Save your short answers per level (`level-01-answers.md` .. `level-03-answers.md`). |
| **[`docs/API_AND_ROBOT.md`](./docs/API_AND_ROBOT.md)** | Single reference doc with plain-English terms, robot limits, tool API, and multi-language details. |

*(Put all your work inside `candidate/`. Do **not** modify `packages/` — final evaluation runs your `candidate/` code against a separate canonical copy of `packages/`.)*

---

## Commands You Will Actually Use (Levels 1–2)

| Command | What It Does |
|---|---|
| `npm run dev` | Opens the interactive 3D dashboard (`http://localhost:5173`) — works with Python, JS, and other languages |
| `npm run diagnostic` / `npm run diagnostic:py` | Runs a 1-move example in JS or Python |
| `npm run sim -- --scenario baseline --seed 42` | Runs your controller in the terminal (add `--json` for JSON output) |
| `npm run benchmark -- --scenario baseline --runs 5` | Runs repeated seeded tests (supports `--save-baseline` and `--compare-baseline`) |
| `npm run validate -- --level 1` | Validates Level 1, saves pass to `assessment/results.json`, and unlocks Level 2 |
| `npm run validate -- --level 2` | Validates Level 2 (all 6 scenarios + Black Box handover) and saves pass to `assessment/results.json` |

*(Level 3 has no automated `npm run validate` check — run your own verification & FPS benchmark inside `candidate/vision/`.)*

---

## Level 3 Quick Start — Independent Vision

See [`candidate/vision/README.md`](./candidate/vision/README.md) for setup and input options. From the repository root on Windows:

```powershell
py -3.13 -m pip install -r .\candidate\vision\requirements.txt
py -3.13 .\candidate\vision\test_and_benchmark.py
```

To detect a large white sheet locally, without an API key or training data:

```powershell
py -3.13 .\candidate\vision\runner.py --detect-white-sheet --live camera:0 --display
```

For other plain-English targets, configure the vision API in `candidate\vision\.env`, then run with `--prompt "your target description"`. Press **q** to close the preview. The runner writes its annotated video and tracking data to `candidate\vision\out\`.

---

## Good to Know Up Front

- **Runtime requirement:** Node.js >= 20 runs the ATLAS-6R simulator engine and 3D viewer even when your controller is written in Python or another language.
- **Code structure:** Keep your code inside `candidate/` clean, simple, and easy to explain. (In JS `js-module` mode, avoid Node-only `fs` imports inside `missionController.js` so it also runs inside the browser dashboard.)
- **Unconventional setups (Levels 1–2):** If you build an unconventional architecture outside the standard validator hook, `--override --reason "<explanation>"` on `npm run validate` logs your reason in `assessment/results.json` for live review.
- **Submitting your work:** After each level, commit `candidate/` and `assessment/results.json` (never commit real `.env` API keys!) and push to **your named branch** (`git push -u origin <your-name>`). When done, submit your fork branch link (`https://github.com/<your-username>/project-atlas/tree/<your-name>`).

---

## Assessment Timeline (180 Minutes Total)

| Stage | Task File | Evaluator | Time |
|---|---|---|---:|
| **Level 1** — Pick-and-Place, Obstacles & Real-World Faults | `assessment/level-01/TASK.md` (open) | `npm run validate -- --level 1` | 60 min |
| **Level 2** — The Black Box & Efficiency Challenge | `assessment/level-02/TASK.md` (unlocks after L1) | `npm run validate -- --level 2` | 55 min |
| **Level 3** — Live Prompt-Driven Object Segmentation & Localization *(Independent)* | `assessment/level-03/TASK.md` (open) | Live demo (API key + unseen video/prompt) | 55 min |
| **Final Demonstration** | Live walkthrough, Level 3 live test & Q&A | Interactive review | 10 min |

*(Other files: [`docs/ENGINEERING_LOG_TEMPLATE.md`](./docs/ENGINEERING_LOG_TEMPLATE.md), [`docs/REFERENCES.md`](./docs/REFERENCES.md), exported robot files in `assets/`.)*
