package mujava.testgenerator.tools;

import mujava.MutationSystem;
import org.json.JSONObject;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.lang.management.ManagementFactory;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardOpenOption;
import java.time.Instant;
import java.util.UUID;

/** Raw event timestamps for offline timing calculations. No elapsed time is stored. */
public final class TimestampEventLogger {
    private static final String PROCESS_ID = ManagementFactory.getRuntimeMXBean().getName();

    private TimestampEventLogger() {
    }

    public static String begin(Request request, String phase, int iteration) {
        String spanId = UUID.randomUUID().toString();
        record(request, phase, "begin", spanId, iteration);
        return spanId;
    }

    public static void end(Request request, String phase, String spanId, int iteration) {
        record(request, phase, "end", spanId, iteration);
    }

    private static synchronized void record(Request request, String phase, String edge,
                                            String spanId, int iteration) {
        if (request == null || request.resultModuleHome == null) {
            return;
        }
        JSONObject row = new JSONObject();
        row.put("schema_version", 1);
        row.put("timestamp_utc", Instant.now().toString());
        row.put("monotonic_ns", System.nanoTime());
        row.put("process_id", PROCESS_ID);
        row.put("run_id", request.runId == null ? "" : request.runId);
        row.put("task_id", request.taskId == null ? "" : request.taskId);
        row.put("target_class", request.targetClassName == null ? "" : request.targetClassName);
        row.put("method_signature", request.methodSignature == null ? "" : request.methodSignature);
        row.put("mutant_name", request.mutantName == null ? "" : request.mutantName);
        row.put("outer_loop_round", request.outerLoopRound);
        row.put("semantic_stage", request.semanticStage == null ? "" : request.semanticStage);
        row.put("phase", phase);
        row.put("edge", edge);
        row.put("span_id", spanId);
        row.put("iteration", iteration);
        Path path = Paths.get(request.resultModuleHome, MutationSystem.TESTSET_MODE_LLMS,
                "report", "logs", "timing_events.jsonl");
        try {
            Files.createDirectories(path.getParent());
            Files.write(path, (row.toString() + "\n").getBytes(StandardCharsets.UTF_8),
                    StandardOpenOption.CREATE, StandardOpenOption.APPEND);
        } catch (IOException error) {
            throw new UncheckedIOException("Failed to write timing event: " + path, error);
        }
    }
}
