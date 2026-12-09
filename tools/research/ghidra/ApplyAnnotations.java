// Apply the annotation ledger (docs/map/annotations/<program>.toml, exported to JSON by
// tools.research.annotations) to a FRESH derived project. Never run it on a shared project.
// Phases: "pre" (before auto-analysis): mark the program gcc, set Thumb mode and create the
// ledger and index function entries. "post" (after analysis and RTTI class recovery): types,
// structs, vtable structs, names, prototypes, labels and comments. Ledger names are applied
// as USER_DEFINED last, so they win over names from analysis and class recovery.
// "apply" (on an existing derived project, no analysis): remove what the previously applied
// ledger (applied.json) has and the new one lacks, then run "post". Idempotent.
// Args: <pre|post> <ledger.json> <receipt.json> | apply <ledger.json> <receipt.json> <applied.json>
// @category A6400.Research
import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import ghidra.app.cmd.disassemble.DisassembleCommand;
import ghidra.app.cmd.label.DemanglerCmd;
import ghidra.app.cmd.function.ApplyFunctionSignatureCmd;
import ghidra.app.script.GhidraScript;
import ghidra.app.util.NamespaceUtils;
import ghidra.program.model.address.Address;
import ghidra.program.model.address.AddressSet;
import ghidra.program.model.data.*;
import ghidra.program.model.lang.Register;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.GhidraClass;
import ghidra.program.model.symbol.Namespace;
import ghidra.program.model.symbol.SourceType;
import ghidra.program.model.symbol.Symbol;
import ghidra.program.model.symbol.SymbolType;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;

public class ApplyAnnotations extends GhidraScript {
    private static final CategoryPath CAT = new CategoryPath("/annotations");
    private JsonObject ledger;
    private JsonObject receipt;
    private JsonArray failures;
    private DataTypeManager dtm;
    private int ptrSize;
    private final Map<String, DataType> types = new HashMap<>();

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length != 3 && !(args.length == 4 && args[0].equals("apply"))) {
            throw new IllegalArgumentException(
                    "args: <pre|post> <ledger.json> <receipt.json> | apply <ledger.json> <receipt.json> <applied.json>");
        }
        ledger = JsonParser.parseString(Files.readString(Path.of(args[1]), StandardCharsets.UTF_8))
                .getAsJsonObject();
        Path receiptPath = Path.of(args[2]);
        receipt = Files.exists(receiptPath)
                ? JsonParser.parseString(Files.readString(receiptPath)).getAsJsonObject()
                : new JsonObject();
        failures = receipt.has("failures") ? receipt.getAsJsonArray("failures") : new JsonArray();
        receipt.add("failures", failures);
        String sha = ledger.get("image_sha256").getAsString();
        if (!sha.isEmpty() && !sha.equalsIgnoreCase(currentProgram.getExecutableSHA256())) {
            throw new IllegalArgumentException("program SHA-256 differs from the ledger image");
        }
        dtm = currentProgram.getDataTypeManager();
        ptrSize = ledger.get("pointer_size").getAsInt();
        long t0 = System.currentTimeMillis();
        if (args[0].equals("pre")) {
            pre();
            receipt.addProperty("pre_seconds", (System.currentTimeMillis() - t0) / 1000.0);
            receipt.addProperty("status", "pre-done");
        } else if (args[0].equals("drift")) {
            receipt = new JsonObject();               // receipt path = the drift report; read-only
            failures = new JsonArray();
            receipt.add("failures", failures);
            receipt.add("drift", drift());
            receipt.addProperty("status", "ok");
        } else if (args[0].equals("apply")) {
            receipt = new JsonObject();
            failures = new JsonArray();
            receipt.add("failures", failures);
            Path prev = Path.of(args[3]);
            if (Files.exists(prev)) {
                removeStale(JsonParser.parseString(Files.readString(prev, StandardCharsets.UTF_8))
                        .getAsJsonObject());
            }
            post();
            receipt.addProperty("apply_seconds", (System.currentTimeMillis() - t0) / 1000.0);
            receipt.addProperty("function_count", currentProgram.getFunctionManager().getFunctionCount());
            receipt.addProperty("status", "ok");
        } else if (args[0].equals("post")) {
            post();
            receipt.addProperty("post_seconds", (System.currentTimeMillis() - t0) / 1000.0);
            receipt.addProperty("function_count", currentProgram.getFunctionManager().getFunctionCount());
            receipt.addProperty("status", "ok");
        } else {
            throw new IllegalArgumentException("unknown phase " + args[0]);
        }
        Gson gson = new GsonBuilder().setPrettyPrinting().create();
        Files.writeString(receiptPath, gson.toJson(receipt), StandardCharsets.UTF_8);
    }

    private Address addr(long value) {
        return toAddr(value);
    }

    private void fail(String what, Exception e) {
        failures.add(what + ": " + (e == null ? "failed" : e.getMessage()));
    }

    // ---------------------------------------------------------------- pre

    private void pre() throws Exception {
        currentProgram.setCompiler("gcc");   // RecoverClassesFromRTTIScript checks this
        Register tmode = currentProgram.getRegister("TMode");
        AddressSet thumb = new AddressSet();
        AddressSet arm = new AddressSet();
        for (JsonElement e : ledger.getAsJsonArray("index_entries")) {
            thumb.add(addr(e.getAsLong()));
        }
        for (JsonElement e : ledger.getAsJsonArray("functions")) {
            JsonObject f = e.getAsJsonObject();
            (f.get("thumb").getAsBoolean() ? thumb : arm).add(addr(f.get("addr").getAsLong()));
        }
        for (JsonElement e : ledger.getAsJsonArray("vtables")) {
            for (JsonElement s : e.getAsJsonObject().getAsJsonArray("slot")) {
                JsonElement impl = s.getAsJsonObject().get("impl");
                if (impl != null && !impl.isJsonNull()) {
                    thumb.add(addr(impl.getAsLong()));
                }
            }
        }
        if (tmode != null) {
            for (Address a : thumb.getAddresses(true)) {
                currentProgram.getProgramContext().setValue(tmode, a, a, BigInteger.ONE);
            }
        }
        AddressSet all = new AddressSet(thumb);
        all.add(arm);
        new DisassembleCommand(all, null, true).applyTo(currentProgram, monitor);
        int created = 0;
        for (Address a : all.getAddresses(true)) {
            if (getFunctionAt(a) == null && createFunction(a, null) != null) {
                created++;
            }
        }
        receipt.addProperty("seed_entries", all.getNumAddresses());
        receipt.addProperty("seed_functions_created", created);
        if (ledger.has("rtti")) {
            rttiAnchors(ledger.getAsJsonObject("rtti"));
        }
    }

    // RTTI pre-step: a raw import has no typeinfo symbols, so RecoverClassesFromRTTIScript
    // finds no anchors. Label the special __cxxabiv1 vtables, every class typeinfo (_ZTI),
    // its name string (_ZTS) and the primary vtable (_ZTV) with the mangled names, demangle
    // them into class namespaces, and type the typeinfo words and vtable headers.
    private boolean mangled(Address a, String sym) {
        try {
            currentProgram.getSymbolTable().createLabel(a, sym, SourceType.IMPORTED);
            return new DemanglerCmd(a, sym).applyTo(currentProgram, monitor);
        } catch (Exception e) {
            fail("rtti label " + sym + " at " + a, e);
            return false;
        }
    }

    private void words(Address a, int n, boolean firstIsOffset) {
        try {
            clearListing(a, a.add(4L * n - 1));
            for (int i = 0; i < n; i++) {
                createData(a.add(4L * i), i == 0 && firstIsOffset
                        ? IntegerDataType.dataType : PointerDataType.dataType);
            }
        } catch (Exception e) {
            fail("rtti data at " + a, e);
        }
    }

    // Split the RTTI data ranges out of the raw block and clear their execute flag.
    private int dataRanges(JsonArray ranges) {
        var mem = currentProgram.getMemory();
        int done = 0;
        for (JsonElement e : ranges) {
            JsonArray r = e.getAsJsonArray();
            Address lo = addr(r.get(0).getAsLong());
            Address hi = addr(r.get(1).getAsLong());
            try {
                var b = mem.getBlock(lo);
                if (b == null || !b.contains(hi.subtract(1))) {
                    fail("rtti range " + lo + " spans blocks", null);
                    continue;
                }
                if (!b.getStart().equals(lo)) {
                    mem.split(b, lo);
                    b = mem.getBlock(lo);
                }
                if (b.getEnd().compareTo(hi) >= 0) {
                    mem.split(b, hi);
                    b = mem.getBlock(lo);
                }
                b.setExecute(false);
                b.setWrite(false);
                done++;
            } catch (Exception ex) {
                fail("rtti range " + lo, ex);
            }
        }
        return done;
    }

    private void rttiAnchors(JsonObject rtti) {
        int specials = 0, tinfos = 0, names = 0, vtabs = 0, demangled = 0;
        if (rtti.has("data_ranges")) {
            receipt.addProperty("rtti_pre_data_ranges", dataRanges(rtti.getAsJsonArray("data_ranges")));
        }
        for (JsonElement e : rtti.getAsJsonArray("specials")) {
            JsonObject s = e.getAsJsonObject();
            Address v = addr(s.get("vtable").getAsLong());
            words(v, 2, true);
            if (mangled(v, "_ZTV" + s.get("raw").getAsString())) {
                demangled++;
            }
            // the special class's own typeinfo: RTTIGccClassRecoverer starts from these
            JsonElement ti = s.get("typeinfo");
            JsonElement tr = s.get("typeinfo_raw");
            if (ti != null && !ti.isJsonNull() && tr != null && !tr.isJsonNull()) {
                Address t = addr(ti.getAsLong());
                words(t, 3, false);
                if (mangled(t, "_ZTI" + tr.getAsString())) {
                    demangled++;
                }
            }
            specials++;
        }
        for (JsonElement e : rtti.getAsJsonArray("typeinfos")) {
            JsonObject t = e.getAsJsonObject();
            Address a = addr(t.get("addr").getAsLong());
            String raw = t.get("raw").getAsString();
            // vmi: vptr and name only (flags and base records are typed by the recovery)
            words(a, t.get("kind").getAsString().equals("vmi") ? 2 : t.get("words").getAsInt(), false);
            if (mangled(a, "_ZTI" + raw)) {
                demangled++;
            }
            tinfos++;
            Address n = addr(t.get("name_addr").getAsLong());
            try {
                clearListing(n, n.add(raw.length()));
                createAsciiString(n);
                names++;
            } catch (Exception ex) {
                fail("rtti name string at " + n, ex);
            }
            mangled(n, "_ZTS" + raw);
        }
        for (JsonElement e : rtti.getAsJsonArray("vtables")) {
            JsonObject v = e.getAsJsonObject();
            Address a = addr(v.get("addr").getAsLong());
            words(a, 2, true);
            if (mangled(a, "_ZTV" + v.get("raw").getAsString())) {
                demangled++;
            }
            vtabs++;
        }
        receipt.addProperty("rtti_pre_specials", specials);
        receipt.addProperty("rtti_pre_typeinfos", tinfos);
        receipt.addProperty("rtti_pre_name_strings", names);
        receipt.addProperty("rtti_pre_vtables", vtabs);
        receipt.addProperty("rtti_pre_demangled", demangled);
        receipt.addProperty("rtti_pre_class_symbols", classSymbols());
    }

    private int classSymbols() {
        int classes = 0;
        for (Symbol s : currentProgram.getSymbolTable().getDefinedSymbols()) {
            if (s.getSymbolType() == SymbolType.CLASS) {
                classes++;
            }
        }
        return classes;
    }

    // ---------------------------------------------------------------- post

    private DataType prim(String base) {
        switch (base) {
            case "void": return VoidDataType.dataType;
            case "u8": return ByteDataType.dataType;
            case "i8": return SignedByteDataType.dataType;
            case "bool": return BooleanDataType.dataType;
            case "char": return CharDataType.dataType;
            case "u16": return UnsignedShortDataType.dataType;
            case "i16": return ShortDataType.dataType;
            case "u32": return UnsignedIntegerDataType.dataType;
            case "i32": return IntegerDataType.dataType;
            case "u64": return UnsignedLongLongDataType.dataType;
            case "i64": return LongLongDataType.dataType;
            default: return null;
        }
    }

    private DataType resolve(JsonObject t) {
        String base = t.get("base").getAsString();
        DataType dt = prim(base);
        if (dt == null) {
            dt = types.get(base);
        }
        if (dt == null) {
            throw new IllegalArgumentException("unknown type " + base);
        }
        for (int i = 0; i < t.get("ptr").getAsInt(); i++) {
            dt = new PointerDataType(dt, ptrSize, dtm);
        }
        int count = t.get("count").getAsInt();
        if (count > 0) {
            dt = new ArrayDataType(dt, count, dt.getLength(), dtm);
        }
        return dt;
    }

    private FunctionDefinitionDataType signature(String name, JsonObject proto) {
        FunctionDefinitionDataType fd = new FunctionDefinitionDataType(CAT, name + "_t", dtm);
        fd.setReturnType(resolve(proto.getAsJsonObject("ret")));
        JsonArray params = proto.getAsJsonArray("params");
        ParameterDefinition[] defs = new ParameterDefinition[params.size()];
        for (int i = 0; i < params.size(); i++) {
            JsonObject p = params.get(i).getAsJsonObject();
            defs[i] = new ParameterDefinitionImpl(p.get("name").getAsString(),
                    resolve(p.getAsJsonObject("type")), null);
        }
        fd.setArguments(defs);
        return fd;
    }

    private Function ensureFunction(Address a) throws Exception {
        Function f = getFunctionAt(a);
        if (f == null) {
            disassemble(a);
            f = createFunction(a, null);
        }
        return f;
    }

    private void nameFunction(Function f, String full) throws Exception {
        int cut = full.lastIndexOf("::");
        Namespace ns = currentProgram.getGlobalNamespace();
        String name = full;
        if (cut > 0) {
            ns = NamespaceUtils.createNamespaceHierarchy(full.substring(0, cut), null,
                    currentProgram, SourceType.USER_DEFINED);
            name = full.substring(cut + 2);
        }
        f.getSymbol().setNameAndNamespace(name, ns, SourceType.USER_DEFINED);
    }

    private void applyFunction(long entry, String name, JsonElement proto, String comment) {
        try {
            Function f = ensureFunction(addr(entry));
            if (f == null) {
                fail("function " + name, null);
                return;
            }
            nameFunction(f, name);
            if (proto != null && !proto.isJsonNull()) {
                FunctionDefinitionDataType sig = signature(name.replace("::", "_"), proto.getAsJsonObject());
                if (!new ApplyFunctionSignatureCmd(f.getEntryPoint(), sig, SourceType.USER_DEFINED)
                        .applyTo(currentProgram, monitor)) {
                    fail("prototype " + name, null);
                }
            }
            if (comment != null && !comment.isEmpty()) {
                f.setComment(comment);
            }
            receipt.addProperty("n_functions_named", count("n_functions_named") + 1);
        } catch (Exception e) {
            fail("function " + name, e);
        }
    }

    private int count(String key) {
        return receipt.has(key) ? receipt.get(key).getAsInt() : 0;
    }

    private void post() throws Exception {
        recordRecoveredClasses();
        // 1. struct shells (ledger structs and vtable structs), so pointers can reference them
        Map<String, JsonObject> structs = new HashMap<>();
        for (JsonElement e : ledger.getAsJsonArray("structs")) {
            JsonObject s = e.getAsJsonObject();
            structs.put(s.get("name").getAsString(), s);
            StructureDataType sd = new StructureDataType(CAT, s.get("name").getAsString(),
                    s.get("size").getAsInt(), dtm);
            sd.setDescription(s.get("comment").getAsString());
            types.put(sd.getName(), dtm.addDataType(sd, DataTypeConflictHandler.REPLACE_HANDLER));
        }
        for (JsonElement e : ledger.getAsJsonArray("vtables")) {
            JsonObject v = e.getAsJsonObject();
            StructureDataType sd = new StructureDataType(CAT, v.get("struct").getAsString(),
                    v.get("slots").getAsInt() * ptrSize, dtm);
            types.put(sd.getName(), dtm.addDataType(sd, DataTypeConflictHandler.REPLACE_HANDLER));
        }
        // 2. struct fields
        for (JsonObject s : structs.values()) {
            Structure st = (Structure) types.get(s.get("name").getAsString());
            for (JsonElement fe : s.getAsJsonArray("fields")) {
                JsonObject f = fe.getAsJsonObject();
                try {
                    DataType dt = resolve(f.getAsJsonObject("type"));
                    st.replaceAtOffset(f.get("offset").getAsInt(), dt, dt.getLength(),
                            f.get("name").getAsString(), f.get("comment").getAsString());
                } catch (Exception ex) {
                    fail("field " + st.getName() + "." + f.get("name").getAsString(), ex);
                }
            }
        }
        // 3. vtables: slot fields, data at the vtable, slot functions
        for (JsonElement e : ledger.getAsJsonArray("vtables")) {
            JsonObject v = e.getAsJsonObject();
            String cls = v.get("class").getAsString();
            Structure st = (Structure) types.get(v.get("struct").getAsString());
            int slots = v.get("slots").getAsInt();
            Map<Integer, JsonObject> named = new HashMap<>();
            for (JsonElement se : v.getAsJsonArray("slot")) {
                named.put(se.getAsJsonObject().get("offset").getAsInt(), se.getAsJsonObject());
            }
            for (int i = 0; i < slots; i++) {
                int off = i * ptrSize;
                JsonObject s = named.get(off);
                DataType target = VoidDataType.dataType;
                String fname = String.format("slot_%03x", off);
                String comment = null;
                if (s != null) {
                    fname = s.get("name").getAsString();
                    comment = s.get("comment").getAsString();
                    JsonElement proto = s.get("prototype");
                    if (proto != null && !proto.isJsonNull()) {
                        target = dtm.addDataType(signature(cls.replace("::", "_") + "_" + fname,
                                proto.getAsJsonObject()), DataTypeConflictHandler.REPLACE_HANDLER);
                    }
                }
                st.replaceAtOffset(off, new PointerDataType(target, ptrSize, dtm), ptrSize, fname, comment);
            }
            try {
                Address va = addr(v.get("addr").getAsLong());
                clearListing(va, va.add(st.getLength() - 1));
                createData(va, st);
                createLabel(va, cls.replace("::", "_") + "_vtable", true, SourceType.USER_DEFINED);
                setPlateComment(va, cls + " vtable (" + v.get("comment").getAsString() + ")");
            } catch (Exception ex) {
                fail("vtable data " + cls, ex);
            }
            for (JsonObject s : named.values()) {
                JsonElement impl = s.get("impl");
                if (impl != null && !impl.isJsonNull()) {
                    applyFunction(impl.getAsLong(), cls + "::" + s.get("name").getAsString(),
                            s.get("prototype"), s.get("comment").getAsString());
                }
            }
        }
        // 4. ledger functions (after slots: an explicit function entry wins)
        for (JsonElement e : ledger.getAsJsonArray("functions")) {
            JsonObject f = e.getAsJsonObject();
            applyFunction(f.get("addr").getAsLong(), f.get("name").getAsString(),
                    f.get("prototype"), f.get("comment").getAsString());
        }
        // 5. labels and comments
        for (JsonElement e : ledger.getAsJsonArray("labels")) {
            JsonObject l = e.getAsJsonObject();
            try {
                Address a = addr(l.get("addr").getAsLong());
                createLabel(a, l.get("name").getAsString(), true, SourceType.USER_DEFINED);
                if (!l.get("comment").getAsString().isEmpty()) {
                    setPreComment(a, l.get("comment").getAsString());
                }
            } catch (Exception ex) {
                fail("label " + l.get("name").getAsString(), ex);
            }
        }
        for (JsonElement e : ledger.getAsJsonArray("comments")) {
            JsonObject c = e.getAsJsonObject();
            Address a = addr(c.get("addr").getAsLong());
            String text = c.get("text").getAsString() + " [" + c.get("evidence").toString() + "]";
            switch (c.get("kind").getAsString()) {
                case "eol": setEOLComment(a, text); break;
                case "plate": setPlateComment(a, text); break;
                case "post": setPostComment(a, text); break;
                default: setPreComment(a, text);
            }
        }
        receipt.addProperty("structs", structs.size());
        receipt.addProperty("vtables", ledger.getAsJsonArray("vtables").size());
    }

    // ---------------------------------------------------------------- drift (read-only)

    private String fullName(Function f) {
        String ns = f.getParentNamespace().isGlobal() ? "" : f.getParentNamespace().getName(true) + "::";
        return ns + f.getName();
    }

    private JsonArray drift() {
        JsonArray out = new JsonArray();
        java.util.function.BiConsumer<String, String> add = (what, detail) -> {
            JsonObject d = new JsonObject();
            d.addProperty("what", what);
            d.addProperty("detail", detail);
            out.add(d);
        };
        for (Map.Entry<Long, String> e : namedAddrs(ledger).entrySet()) {
            Function f = getFunctionAt(addr(e.getKey()));
            String want = e.getValue();
            if (f == null) {
                add.accept("function", String.format("0x%X %s: no function", e.getKey(), want));
            } else if (!fullName(f).equals(want)) {
                add.accept("function", String.format("0x%X %s: Ghidra has %s", e.getKey(), want, fullName(f)));
            }
        }
        for (JsonElement e : ledger.getAsJsonArray("labels")) {
            JsonObject l = e.getAsJsonObject();
            boolean found = false;
            for (Symbol s : currentProgram.getSymbolTable().getSymbols(addr(l.get("addr").getAsLong()))) {
                found |= s.getName().equals(l.get("name").getAsString());
            }
            if (!found) {
                add.accept("label", String.format("0x%X %s: missing", l.get("addr").getAsLong(),
                        l.get("name").getAsString()));
            }
        }
        java.util.List<JsonObject> structs = new java.util.ArrayList<>();
        for (JsonElement e : ledger.getAsJsonArray("structs")) {
            structs.add(e.getAsJsonObject());
        }
        for (JsonObject s : structs) {
            DataType dt = dtm.getDataType(CAT, s.get("name").getAsString());
            if (!(dt instanceof Structure)) {
                add.accept("struct", s.get("name").getAsString() + ": missing");
                continue;
            }
            Structure st = (Structure) dt;
            for (JsonElement fe : s.getAsJsonArray("fields")) {
                JsonObject f = fe.getAsJsonObject();
                DataTypeComponent c = st.getComponentAt(f.get("offset").getAsInt());
                if (c == null || c.getOffset() != f.get("offset").getAsInt()
                        || !f.get("name").getAsString().equals(c.getFieldName())) {
                    add.accept("field", String.format("%s+0x%X %s: Ghidra has %s", st.getName(),
                            f.get("offset").getAsInt(), f.get("name").getAsString(),
                            c == null ? "nothing" : c.getFieldName()));
                }
            }
        }
        for (JsonElement e : ledger.getAsJsonArray("vtables")) {
            JsonObject v = e.getAsJsonObject();
            DataType dt = dtm.getDataType(CAT, v.get("struct").getAsString());
            if (!(dt instanceof Structure)) {
                add.accept("vtable", v.get("struct").getAsString() + ": missing");
                continue;
            }
            for (JsonElement se : v.getAsJsonArray("slot")) {
                JsonObject sl = se.getAsJsonObject();
                DataTypeComponent c = ((Structure) dt).getComponentAt(sl.get("offset").getAsInt());
                if (c == null || !sl.get("name").getAsString().equals(c.getFieldName())) {
                    add.accept("slot", String.format("%s+0x%X %s: Ghidra has %s", dt.getName(),
                            sl.get("offset").getAsInt(), sl.get("name").getAsString(),
                            c == null ? "nothing" : c.getFieldName()));
                }
            }
        }
        for (JsonElement e : ledger.getAsJsonArray("comments")) {
            JsonObject c = e.getAsJsonObject();
            Address a = addr(c.get("addr").getAsLong());
            ghidra.program.model.listing.CommentType type;
            switch (c.get("kind").getAsString()) {
                case "eol": type = ghidra.program.model.listing.CommentType.EOL; break;
                case "plate": type = ghidra.program.model.listing.CommentType.PLATE; break;
                case "post": type = ghidra.program.model.listing.CommentType.POST; break;
                default: type = ghidra.program.model.listing.CommentType.PRE;
            }
            String have = currentProgram.getListing().getComment(type, a);
            if (have == null || !have.startsWith(c.get("text").getAsString())) {
                add.accept("comment", String.format("0x%X %s: differs", c.get("addr").getAsLong(),
                        c.get("kind").getAsString()));
            }
        }
        return out;
    }

    // ---------------------------------------------------------------- apply: removals

    private Map<Long, String> namedAddrs(JsonObject l) {
        Map<Long, String> out = new HashMap<>();
        for (JsonElement e : l.getAsJsonArray("vtables")) {
            String cls = e.getAsJsonObject().get("class").getAsString();
            for (JsonElement s : e.getAsJsonObject().getAsJsonArray("slot")) {
                JsonElement impl = s.getAsJsonObject().get("impl");
                if (impl != null && !impl.isJsonNull()) {
                    out.put(impl.getAsLong(), cls + "::" + s.getAsJsonObject().get("name").getAsString());
                }
            }
        }
        for (JsonElement e : l.getAsJsonArray("functions")) {
            out.put(e.getAsJsonObject().get("addr").getAsLong(), e.getAsJsonObject().get("name").getAsString());
        }
        return out;
    }

    private static String shortName(String full) {
        int cut = full.lastIndexOf("::");
        return cut < 0 ? full : full.substring(cut + 2);
    }

    private void removeStale(JsonObject prev) throws Exception {
        int names = 0, labels = 0, comments = 0, types = 0, vtabs = 0;
        var st = currentProgram.getSymbolTable();
        Map<Long, String> now = namedAddrs(ledger);
        for (Map.Entry<Long, String> e : namedAddrs(prev).entrySet()) {
            if (e.getValue().equals(now.get(e.getKey()))) {
                continue;
            }
            Function f = getFunctionAt(addr(e.getKey()));
            if (f != null && f.getSymbol().getSource() == SourceType.USER_DEFINED
                    && f.getName().equals(shortName(e.getValue()))) {
                st.removeSymbolSpecial(f.getSymbol());       // back to the default FUN_ name
                names++;
            }
        }
        Map<Long, String> nowLabels = new HashMap<>();
        for (JsonElement e : ledger.getAsJsonArray("labels")) {
            nowLabels.put(e.getAsJsonObject().get("addr").getAsLong(), e.getAsJsonObject().get("name").getAsString());
        }
        for (JsonElement e : prev.getAsJsonArray("labels")) {
            JsonObject l = e.getAsJsonObject();
            long a = l.get("addr").getAsLong();
            String name = l.get("name").getAsString();
            if (name.equals(nowLabels.get(a))) {
                continue;
            }
            for (Symbol s : st.getSymbols(addr(a))) {
                if (s.getName().equals(name) && s.getSource() == SourceType.USER_DEFINED) {
                    s.delete();
                    labels++;
                }
            }
            if (!l.get("comment").getAsString().isEmpty() && !nowLabels.containsKey(a)) {
                setPreComment(addr(a), null);
            }
        }
        java.util.Set<String> nowComments = new java.util.HashSet<>();
        for (JsonElement e : ledger.getAsJsonArray("comments")) {
            JsonObject c = e.getAsJsonObject();
            nowComments.add(c.get("addr").getAsLong() + "/" + c.get("kind").getAsString());
        }
        for (JsonElement e : prev.getAsJsonArray("comments")) {
            JsonObject c = e.getAsJsonObject();
            if (nowComments.contains(c.get("addr").getAsLong() + "/" + c.get("kind").getAsString())) {
                continue;
            }
            Address a = addr(c.get("addr").getAsLong());
            switch (c.get("kind").getAsString()) {
                case "eol": setEOLComment(a, null); break;
                case "plate": setPlateComment(a, null); break;
                case "post": setPostComment(a, null); break;
                default: setPreComment(a, null);
            }
            comments++;
        }
        java.util.Set<String> nowTypes = new java.util.HashSet<>();
        for (JsonElement e : ledger.getAsJsonArray("structs")) {
            nowTypes.add(e.getAsJsonObject().get("name").getAsString());
        }
        java.util.Set<Long> nowVt = new java.util.HashSet<>();
        for (JsonElement e : ledger.getAsJsonArray("vtables")) {
            nowTypes.add(e.getAsJsonObject().get("struct").getAsString());
            nowVt.add(e.getAsJsonObject().get("addr").getAsLong());
        }
        for (JsonElement e : prev.getAsJsonArray("vtables")) {
            JsonObject v = e.getAsJsonObject();
            long a = v.get("addr").getAsLong();
            if (nowVt.contains(a)) {
                continue;
            }
            Address va = addr(a);
            clearListing(va);
            setPlateComment(va, null);
            for (Symbol s : st.getSymbols(va)) {
                if (s.getSource() == SourceType.USER_DEFINED && s.getName().endsWith("_vtable")) {
                    s.delete();
                }
            }
            vtabs++;
        }
        java.util.List<String> prevTypes = new java.util.ArrayList<>();
        for (JsonElement e : prev.getAsJsonArray("structs")) {
            prevTypes.add(e.getAsJsonObject().get("name").getAsString());
        }
        for (JsonElement e : prev.getAsJsonArray("vtables")) {
            prevTypes.add(e.getAsJsonObject().get("struct").getAsString());
        }
        for (String t : prevTypes) {
            if (nowTypes.contains(t)) {
                continue;
            }
            DataType dt = dtm.getDataType(CAT, t);
            if (dt != null && dtm.remove(dt)) {
                types++;
            }
        }
        receipt.addProperty("removed_function_names", names);
        receipt.addProperty("removed_labels", labels);
        receipt.addProperty("removed_comments", comments);
        receipt.addProperty("removed_structs", types);
        receipt.addProperty("removed_vtables", vtabs);
    }

    private void recordRecoveredClasses() {
        int classes = 0;
        for (Symbol s : currentProgram.getSymbolTable().getDefinedSymbols()) {
            if (s.getSymbolType() == SymbolType.CLASS) {
                classes++;
            }
        }
        int vtables = 0;
        int vftables = 0;
        for (Symbol s : currentProgram.getSymbolTable().getSymbols("vftable")) {
            vftables++;
        }
        for (Symbol s : currentProgram.getSymbolTable().getSymbols("vtable")) {
            vtables++;
        }
        receipt.addProperty("rtti_vftable_symbols", vftables);
        Category cd = dtm.getCategory(new CategoryPath("/ClassDataTypes"));
        receipt.addProperty("rtti_class_namespaces", classes);
        receipt.addProperty("rtti_vtable_symbols", vtables);
        receipt.addProperty("rtti_class_datatype_categories",
                cd == null ? 0 : cd.getCategories().length);
    }
}
