// Apply the annotation ledger (docs/map/annotations/<program>.toml, exported to JSON by
// tools.research.annotations) to a FRESH derived project. Never run it on a shared project.
// Phases: "pre" (before auto-analysis): mark the program gcc, set Thumb mode and create the
// ledger and index function entries. "post" (after analysis and RTTI class recovery): types,
// structs, vtable structs, names, prototypes, labels and comments. Ledger names are applied
// as USER_DEFINED last, so they win over names from analysis and class recovery.
// Args: <phase> <ledger.json> <receipt.json>
// @category A6400.Research
import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import ghidra.app.cmd.disassemble.DisassembleCommand;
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
        if (args.length != 3) {
            throw new IllegalArgumentException("args: <pre|post> <ledger.json> <receipt.json>");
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

    private void recordRecoveredClasses() {
        int classes = 0;
        for (Symbol s : currentProgram.getSymbolTable().getDefinedSymbols()) {
            if (s.getSymbolType() == SymbolType.CLASS) {
                classes++;
            }
        }
        int vtables = 0;
        for (Symbol s : currentProgram.getSymbolTable().getSymbols("vftable")) {
            vtables++;
        }
        for (Symbol s : currentProgram.getSymbolTable().getSymbols("vtable")) {
            vtables++;
        }
        Category cd = dtm.getCategory(new CategoryPath("/ClassDataTypes"));
        receipt.addProperty("rtti_class_namespaces", classes);
        receipt.addProperty("rtti_vtable_symbols", vtables);
        receipt.addProperty("rtti_class_datatype_categories",
                cd == null ? 0 : cd.getCategories().length);
    }
}
