# TestCTRL source pin

- Paper: *Automated Unit Test Generation via Chain-of-Thought Prompt and
  Reinforcement Learning from Coverage Feedback* (TestCTRL), ACM TOSEM 2026.
- DOI: <https://doi.org/10.1145/3745765>.
- Replication package: <https://doi.org/10.6084/m9.figshare.28235750.v1>.
- Local read-only snapshot: `Baselines/sources/TestCTRL`.

The snapshot contains training, PPO, inference, evaluation scripts, and
datasets. Its `checkpoints/` and `pretrain/` subdirectories contain no model
files, so the native policy/reward checkpoints cannot be executed locally.
Never train, install, or generate artifacts under `sources/TestCTRL`; all
adaptation code and run output belong under `adapters/TestCTRL` and `runs/`.
