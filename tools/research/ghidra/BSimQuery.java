// Query a BSim database (H2, built from derived projects only by `derived_ghidra bsim add`)
// with functions of the current program and write the nearest matches as JSON.
// Read-only on the program (run with -readOnly, or live on the derived server backend).
// Args: <bsimURL> <out.json> <similarity> <max> <addr|name>...
// @category A6400.Research
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import ghidra.app.script.GhidraScript;
import ghidra.features.bsim.query.BSimClientFactory;
import ghidra.features.bsim.query.FunctionDatabase;
import ghidra.features.bsim.query.GenSignatures;
import ghidra.features.bsim.query.description.FunctionDescription;
import ghidra.features.bsim.query.protocol.QueryNearest;
import ghidra.features.bsim.query.protocol.ResponseNearest;
import ghidra.features.bsim.query.protocol.SimilarityNote;
import ghidra.features.bsim.query.protocol.SimilarityResult;
import ghidra.program.model.listing.Function;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

public class BSimQuery extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] a = getScriptArgs();
        if (a.length < 5) {
            throw new IllegalArgumentException("args: <bsimURL> <out.json> <similarity> <max> <addr|name>...");
        }
        URL url = BSimClientFactory.deriveBSimURL(a[0]);
        JsonObject out = new JsonObject();
        out.addProperty("program", currentProgram.getName());
        JsonArray queries = new JsonArray();
        out.add("queries", queries);
        List<Function> funcs = new ArrayList<>();
        for (int i = 4; i < a.length; i++) {
            Function f = null;
            try {
                f = getFunctionAt(toAddr(a[i]));
            } catch (Exception e) {
                f = null;
            }
            if (f == null) {
                List<Function> named = getGlobalFunctions(a[i]);
                f = named.isEmpty() ? null : named.get(0);
            }
            if (f == null) {
                JsonObject q = new JsonObject();
                q.addProperty("query", a[i]);
                q.addProperty("error", "no function");
                queries.add(q);
            } else {
                funcs.add(f);
            }
        }
        try (FunctionDatabase db = BSimClientFactory.buildClient(url, false)) {
            if (!db.initialize()) {
                throw new IllegalStateException(db.getLastError().message);
            }
            GenSignatures gen = new GenSignatures(false);
            gen.setVectorFactory(db.getLSHVectorFactory());
            gen.openProgram(currentProgram, null, null, null, null, null);
            for (Function f : funcs) {
                gen.scanFunction(f);
            }
            QueryNearest q = new QueryNearest();
            q.manage = gen.getDescriptionManager();
            q.max = Integer.parseInt(a[3]);
            q.thresh = Double.parseDouble(a[2]);
            q.signifthresh = 0.0;
            ResponseNearest r = q.execute(db);
            if (r == null) {
                throw new IllegalStateException(db.getLastError().message);
            }
            for (SimilarityResult sim : r.result) {
                FunctionDescription base = sim.getBase();
                JsonObject qo = new JsonObject();
                qo.addProperty("query", "0x" + Long.toHexString(base.getAddress()).toUpperCase());
                qo.addProperty("name", base.getFunctionName());
                qo.addProperty("total", sim.getTotalCount());
                qo.addProperty("has_vector", base.getSignatureRecord() != null);
                JsonArray hits = new JsonArray();
                for (SimilarityNote n : sim) {
                    FunctionDescription m = n.getFunctionDescription();
                    JsonObject h = new JsonObject();
                    h.addProperty("executable", m.getExecutableRecord().getNameExec());
                    h.addProperty("md5", m.getExecutableRecord().getMd5());
                    h.addProperty("function", m.getFunctionName());
                    h.addProperty("addr", "0x" + Long.toHexString(m.getAddress()).toUpperCase());
                    h.addProperty("similarity", n.getSimilarity());
                    h.addProperty("significance", n.getSignificance());
                    hits.add(h);
                }
                qo.add("matches", hits);
                queries.add(qo);
            }
        }
        Files.writeString(Path.of(a[1]), new GsonBuilder().setPrettyPrinting().create().toJson(out),
                StandardCharsets.UTF_8);
    }
}
