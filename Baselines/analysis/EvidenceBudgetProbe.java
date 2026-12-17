package mujava.testgenerator.tools;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import org.json.JSONObject;
import mujava.rl.EvidenceAction;
import mujava.rl.RLEvidenceBuilder;

/** Offline measurement of the production evidence and initial-prompt pipeline. */
public final class EvidenceBudgetProbe {
    private EvidenceBudgetProbe() { }

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            throw new IllegalArgumentException("input.jsonl output.jsonl maxInputTokens maxInputChars");
        }
        int maxTokens = Integer.parseInt(args[2]);
        int maxChars = Integer.parseInt(args[3]);
        PromptBudgetProfile budget = new PromptBudgetProfile(
                "evidence-stat-initial", maxTokens, maxChars, 16000,
                maxTokens * 3, maxChars * 3, 48000, "truncate", true, 1.0, 1.0);
        try (BufferedReader input = Files.newBufferedReader(Paths.get(args[0]), StandardCharsets.UTF_8);
             BufferedWriter output = Files.newBufferedWriter(Paths.get(args[1]), StandardCharsets.UTF_8)) {
            String line;
            while ((line = input.readLine()) != null) {
                if (line.trim().isEmpty()) continue;
                JSONObject item = new JSONObject(line);
                JSONObject result = new JSONObject();
                result.put("sample_index", item.getInt("sample_index"));
                try {
                    String source = new String(Files.readAllBytes(Paths.get(item.getString("evidence_path"))),
                            StandardCharsets.UTF_8);
                    JSONObject full = new JSONObject(source);
                    PromptEvidence base = PromptEvidence.fromFullOutput(full);
                    JSONObject compact = base.toJson();
                    JSONObject core = compact.optJSONObject("canonicalCore");
                    JSONObject noncore = new JSONObject(compact.toString());
                    noncore.remove("canonicalCore");
                    int coreChars = core == null || core.length() == 0 ? 0 : core.toString().length();
                    int noncoreChars = noncore.length() == 0 ? 0 : noncore.toString().length();
                    result.put("core_chars", coreChars);
                    result.put("noncore_candidate_chars", noncoreChars);
                    result.put("core_estimated_tokens", estimate(coreChars));
                    result.put("noncore_candidate_estimated_tokens", estimate(noncoreChars));
                    result.put("core_entry_count", core == null ? 0 : core.length());
                    result.put("noncore_top_level_count", noncore.length());
                    result.put("skip_test_generation", base.skipTestGeneration);
                    JSONObject coreParts = new JSONObject();
                    if (core != null) {
                        for (String key : core.keySet()) {
                            coreParts.put(key, estimate(String.valueOf(core.get(key)).length()));
                        }
                    }
                    JSONObject noncoreParts = new JSONObject();
                    for (String key : noncore.keySet()) {
                        noncoreParts.put(key, estimate(String.valueOf(noncore.get(key)).length()));
                    }
                    result.put("core_part_estimated_tokens", coreParts);
                    result.put("noncore_field_estimated_tokens", noncoreParts);

                    Request request = new Request();
                    request.sourceModuleHome = "";
                    request.projectName = item.optString("project");
                    request.targetClassName = item.optString("target_class_fqn", item.optString("class"));
                    request.methodSignature = item.optString("method");
                    request.mutantName = item.optString("operator");
                    request.taskId = "evidence-stat-" + item.getInt("sample_index");
                    String generatedTestFqn = TestNameUtils.buildGeneratedTestFqn(
                            request.targetClassName, request.mutantName);
                    PromptEvidence coreOnly = new PromptEvidence();
                    if (core != null) {
                        for (String key : core.keySet()) coreOnly.canonicalCore.put(key, core.get(key));
                    }
                    int coreOnlyPromptChars = InitialPromptBuilder.build(
                            request, coreOnly, generatedTestFqn).length();
                    result.put("core_only_prompt_chars", coreOnlyPromptChars);
                    result.put("core_and_template_fit", coreOnlyPromptChars <= maxChars);
                    JSONObject actions = new JSONObject();
                    String baselineBounded = null;
                    JSONObject baselineCompact = compact;
                    for (EvidenceAction action : EvidenceAction.values()) {
                        PromptEvidence profile = action == EvidenceAction.BASELINE
                                ? base : RLEvidenceBuilder.build(full, action);
                        String prompt = InitialPromptBuilder.build(request, profile, generatedTestFqn);
                        String bounded = EvidenceAwarePromptBudgeter.enforce(
                                prompt, budget, request.taskId, "initial");
                        JSONObject sizes = new JSONObject();
                        sizes.put("raw_prompt_chars", prompt.length());
                        sizes.put("bounded_prompt_chars", bounded.length());
                        sizes.put("raw_estimated_tokens", estimate(prompt.length()));
                        sizes.put("bounded_estimated_tokens", estimate(bounded.length()));
                        sizes.put("over_char_budget", prompt.length() > budget.effectiveMaxInputChars());
                        sizes.put("core_retained", profile.canonicalCore.length() == 0
                                || bounded.contains("CANONICAL_CORE:\n" + profile.canonicalCore.toString(2)));
                        sizes.put("same_evidence_as_baseline", profile.toJson().similar(baselineCompact));
                        sizes.put("same_final_prompt_as_baseline", baselineBounded == null || bounded.equals(baselineBounded));
                        if (action == EvidenceAction.BASELINE) baselineBounded = bounded;
                        actions.put(action.name(), sizes);
                    }
                    result.put("actions", actions);
                    result.put("status", "ok");
                } catch (Throwable failure) {
                    result.put("status", "error");
                    result.put("error", failure.getClass().getName() + ": " + failure.getMessage());
                }
                output.write(result.toString());
                output.newLine();
            }
        }
    }

    private static int estimate(int chars) {
        return chars == 0 ? 0 : Math.max(1, (int) Math.ceil(chars / 3.0));
    }
}
