# TestCTRL-DS-Adapted

This adapter draws on TestCTRL's CoT intention/input structure and
coverage-oriented generation idea, using the shared DeepSeek-compatible
backend and Java/mutation evaluation pipeline. It is an inference-only
adaptation: it does not reproduce the paper's CodeLlama/CodeGPT fine-tuning,
reward model, PPO training, or trained policy weights. The local
`sources/TestCTRL/finetune` directory contains training scripts, while the
`checkpoints` and `pretrain` trees contain no usable model files.

## Reproduced workflow

1. Select one deduplicated focal method while retaining all mapped physical
   mutants for later evaluation.
2. Preserve the released inference input shape: `Focal method: ... Test case:`.
   Package and class names are supplied only as compilation-harness coordinates.
3. Make one `testctrl_generation` call. The prompt follows the two CoT
   components described in the original method: focal-method intention and diverse
   possible inputs (typical, boundary, abnormal, and rare cases).
4. Request a deterministic, coverage-oriented JUnit 4 suite. The stage uses
   the project's unified 16,000-token output budget; input budget, temperature,
   and provider settings inherit from `../../configs/llm.properties`.
5. Deterministically normalize package/class coordinates and JUnit 5 spellings.
   No compiler/JUnit feedback is sent back to the model.
6. Compile and run the suite once on the original program. A parse, compile, or
   original-execution failure is an invalid test for end-to-end scoring.
7. For an original-passing suite, collect JaCoCo coverage and execute all mapped
   mutants with the shared isolated executor.

The native reward model and PPO are training-time mechanisms and are not run
here. A coverage-oriented prompt does not reproduce the effect of the trained
TestCTRL policy; results must be labeled `TestCTRL-DS-Adapted` and interpreted
as a same-backend, TestCTRL-inspired comparison.

## Commands

Run from `Baselines`:

```powershell
python -B adapters/TestCTRL/prepare_run.py `
  --manifest data/target_manifest.first10.jsonl `
  --run-dir runs/<new_testctrl_run>

python -B adapters/TestCTRL/run_pipeline.py `
  --run-dir runs/<new_testctrl_run> `
  --mutant-workers 4

python -B adapters/TestCTRL/run_batch.py `
  --manifest data/target_manifest.first10.jsonl `
  --limit 5 `
  --batch-dir runs/<new_testctrl_batch> `
  --workers 5 `
  --mutant-workers 4
```

For a five-mutant smoke run, add `--mutant-limit 5`. This selects the first
five distinct physical mutant files in manifest order, retaining duplicate
association rows for those mutants. It differs from `--limit 5`, which selects
five focal methods and all of their mutants.

An explicitly labeled sensitivity run can pass `--generation-max-tokens N`.
The paper states a 1,024-token output budget, while the released
`predict_llama.py` calls `model.generate(max_new_tokens=2048)`. Earlier
1024/2048-token smoke runs are retained for comparison; the regular adapter
now follows the project's common 16,000-token setting.

## Outputs

- `testctrl_context.json`: native focal-method input and harness coordinates.
- `prompts/` and `responses/`: auditable generation request and response.
- `raw_tests/model_output.txt`: untouched model output.
- `raw_tests/normalized.java` and `parsed/normalization.json`: deterministic
  harness normalization and audit.
- `coverage/final/`: JaCoCo focal-method coverage when available.
- `testctrl_result.json`: terminal single-target result.
- Batch mutation, token, and efficiency summaries follow the common schema.

## Offline verification

```powershell
python -B -m unittest discover -s adapters/TestCTRL -p "test_*.py"
```
