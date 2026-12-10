# SOURCE: Judge calibration sheet (SYNTHETIC DATA)

**Everything here is synthetic.** Questions come from `data/tickets/dev/`, answers from the agent's dev eval runs.

- `answers.csv`: 30 agent answers (15 strong, 15 weak, shuffled), written by `python -m scripts.task4 calib-export`.
  The author fills `human_pass` (1 = pass, 0 = fail) by hand, with the same rubric as the judge (`src/prompts/judge/`),
  **before** running the judge. `human_note` is optional.
- `key.json`: which version wrote each item. Kept out of the sheet so the human scores blind; do not open it before scoring.
- Version: `src.runs.dataset_version("data/calibration")`, recorded in every calibration run file.
