# TestCTRL paper-author code-DeepSeek mapping

| Method element | Paper / released code | Adapter implementation | Status |
|---|---|---|---|
| CoT content | Intention plus possible normal/abnormal inputs; request rare cases when fewer than five categories are found | The single inference prompt requires the same internal analysis and at least five diverse scenario categories | Prompt-level model substitution |
| Policy model | CodeLlama-7B, supervised on CoT-enriched pairs and then optimized with PPO | Shared DeepSeek-compatible model | Not the original weights; identity is `TestCTRL-DS-Adapted` |
| Reward model | CodeGPT regression over focal method + test, predicting line coverage | No inference-time reward call; coverage orientation is encoded in the policy prompt | Faithful to the paper's inference boundary, but cannot reproduce training without weights |
| PPO | Training-time KL-constrained optimization | Not rerun during evaluation | Correctly excluded from inference-time call counts |
| Inference input | `Focal method: <src_fm>\n\nTest case:` | `native_inference_input` preserves this shape; package/class are harness coordinates only | Native semantic input retained |
| Sampling | Published paper: Top-K, temperature 0.6, max output 1,024; released script contains additional fallback decoding experiments | One shared-provider request using project defaults: 16,000 output tokens and common temperature/input settings | Deliberate project-wide configuration substitution; provider does not expose a portable Top-K option |
| Candidate count | One generated suite per focal method; a suite may contain multiple tests | One model call and one complete JUnit 4 suite | Faithful |
| Postprocessing | Released inference accepts output containing `@Test` | Deterministic package/class/JUnit normalization and brace completion, with audit | Harness-only; not an LLM repair |
| Compile/runtime repair | No feedback-repair loop in TestCTRL inference | Failure immediately terminates as invalid | Faithful |
| Coverage | Line coverage is the training reward; evaluation reports line and branch coverage | Common JaCoCo collection after original-program success | Evaluation-only; never fed back to the model |
| Mutation evaluation | Not a native TestCTRL generation signal | Shared isolated MuJava executor after original success | Unified benchmark extension; mutant information is hidden during generation |

The author's `generate_cot_prompt.py` performs separate GPT calls to construct
training data. The paper explicitly states that inference does not call GPT-3.5
to regenerate CoT prompts. Consequently this adapter uses one inference call,
not a three-call intention/plan/code pipeline.
