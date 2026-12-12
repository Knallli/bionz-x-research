// @category A6400.Research
import com.google.gson.Gson;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import ghidra.app.cmd.disassemble.DisassembleCommand;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.address.AddressSet;
import ghidra.program.model.lang.Register;
import ghidra.program.model.listing.FlowOverride;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.pcode.PcodeOpAST;
import ghidra.program.model.pcode.Varnode;
import ghidra.program.model.symbol.SourceType;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.math.BigInteger;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.HexFormat;

public class LibmprBoundedPcode extends GhidraScript {
    // The local output may contain firmware strings. Keep it under artifacts/.
    private static final String IMAGE_SHA = "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12";

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length != 2 || !IMAGE_SHA.equals(currentProgram.getExecutableSHA256()) ||
            currentProgram.getImageBase().getOffset() != 0 || !currentProgram.getLanguageID().toString().startsWith("ARM:LE:32:")) {
            throw new IllegalArgumentException("Expected the two-path ILCE-6400 base-zero ELF program");
        }
        Path output = Path.of(args[1]);
        if (Files.exists(output)) {
            throw new IllegalArgumentException("Refusing to overwrite an existing receipt");
        }
        Gson gson = new Gson();
        DecompInterface decompiler = new DecompInterface();
        var thumb = currentProgram.getRegister("TMode");
        if (thumb == null) {
            throw new IllegalStateException("No Thumb context register");
        }
        try (BufferedReader in = Files.newBufferedReader(Path.of(args[0]));
                BufferedWriter out = Files.newBufferedWriter(output)) {
            decompiler.toggleCCode(true);
            decompiler.toggleSyntaxTree(true);
            if (!decompiler.openProgram(currentProgram)) {
                throw new IllegalStateException("Unable to open the imported program");
            }
            for (String line; (line = in.readLine()) != null;) {
                monitor.checkCancelled();
                JsonObject input = JsonParser.parseString(line).getAsJsonObject();
                JsonObject receipt = examine(input, thumb, decompiler);
                out.write(gson.toJson(receipt));
                out.newLine();
                out.flush();
            }
        } finally {
            decompiler.dispose();
        }
    }

    private JsonObject examine(JsonObject input, Register thumb, DecompInterface decompiler) throws Exception {
        JsonObject receipt = new JsonObject();
        long va = input.get("va").getAsLong();
        Address entry = toAddr(va);
        receipt.addProperty("va", va);
        JsonObject expected = input.getAsJsonObject("insns");
        AddressSet body = new AddressSet();
        MessageDigest bytes = MessageDigest.getInstance("SHA-256");
        JsonObject flows = new JsonObject();
        JsonObject tails = input.getAsJsonObject("tails");
        Function function = getFunctionAt(entry);
        if (function == null && getFunctionContaining(entry) != null) {
            receipt.addProperty("stop", "overlapping-function");
            return receipt;
        }
        for (var item : expected.entrySet()) {
            Address pc = toAddr(Long.parseLong(item.getKey()));
            int size = item.getValue().getAsInt();
            Address end = pc.add(size - 1);
            if (getInstructionAt(pc) == null) {
                currentProgram.getProgramContext().setValue(thumb, pc, end, BigInteger.ONE);
                DisassembleCommand command = new DisassembleCommand(pc, new AddressSet(pc, end), false);
                if (!command.applyTo(currentProgram, monitor)) {
                    receipt.addProperty("stop", "disassembly-refused");
                    receipt.addProperty("pc", pc.getOffset());
                    return receipt;
                }
            }
            Instruction instruction = getInstructionAt(pc);
            if (instruction == null || instruction.getLength() != size ||
                !BigInteger.ONE.equals(currentProgram.getProgramContext().getValue(thumb, pc, false))) {
                receipt.addProperty("stop", "decode-disagrees");
                receipt.addProperty("pc", pc.getOffset());
                return receipt;
            }
            var flow = instruction.getFlowType();
            if (flow.isJump() || flow.isCall() || flow.isTerminal()) {
                JsonObject branches = new JsonObject();
                branches.addProperty("call", flow.isCall());
                branches.addProperty("jump", flow.isJump());
                branches.addProperty("terminal", flow.isTerminal());
                branches.addProperty("computed", flow.isComputed());
                JsonArray targets = new JsonArray();
                for (Address target : instruction.getFlows()) {
                    targets.add(target.getOffset());
                }
                branches.add("targets", targets);
                flows.add(item.getKey(), branches);
                if (tails.has(item.getKey())) {
                    if (!flow.isJump() || targets.size() != 1 ||
                        targets.get(0).getAsLong() != tails.get(item.getKey()).getAsLong()) {
                        receipt.addProperty("stop", "tail-disagrees");
                        receipt.addProperty("pc", pc.getOffset());
                        return receipt;
                    }
                    // Keep a checked tail transfer external to the function body.
                    instruction.setFlowOverride(FlowOverride.CALL_RETURN);
                }
            }
            bytes.update(instruction.getBytes());
            body.add(pc, end);
        }
        receipt.add("flows", flows);
        receipt.addProperty("body_sha256", HexFormat.of().formatHex(bytes.digest()));
        if (function == null) {
            function = currentProgram.getFunctionManager().createFunction(null, entry, body, SourceType.ANALYSIS);
        }
        if (function == null || !function.getBody().equals(body)) {
            receipt.addProperty("stop", "body-disagrees");
            return receipt;
        }
        DecompileResults result = decompiler.decompileFunction(function, 5, monitor);
        if (!result.decompileCompleted() || result.getHighFunction() == null || result.getDecompiledFunction() == null) {
            receipt.addProperty("stop", "decompiler-refused");
            receipt.addProperty("detail", result.getErrorMessage());
            return receipt;
        }
        receipt.addProperty("warning", result.getErrorMessage());
        receipt.addProperty("c", result.getDecompiledFunction().getC());
        JsonArray blocks = new JsonArray();
        for (var block : result.getHighFunction().getBasicBlocks()) {
            JsonObject row = new JsonObject();
            row.addProperty("index", block.getIndex());
            row.addProperty("start", block.getStart().getOffset());
            row.addProperty("end", block.getStop().getOffset());
            JsonArray successors = new JsonArray();
            for (int i = 0; i < block.getOutSize(); i++) {
                successors.add(block.getOut(i).getIndex());
            }
            row.add("successors", successors);
            blocks.add(row);
        }
        receipt.add("blocks", blocks);
        JsonArray ops = new JsonArray();
        var all = result.getHighFunction().getPcodeOps();
        while (all.hasNext()) {
            PcodeOpAST op = all.next();
            JsonObject node = new JsonObject();
            node.addProperty("pc", op.getSeqnum().getTarget().getOffset());
            node.addProperty("sequence", op.getSeqnum().getTime());
            node.addProperty("op", op.getMnemonic());
            node.addProperty("block", op.getParent().getIndex());
            if (op.getOutput() != null) {
                node.add("out", varnode(op.getOutput()));
            }
            JsonArray operands = new JsonArray();
            for (Varnode operand : op.getInputs()) {
                operands.add(varnode(operand));
            }
            node.add("in", operands);
            ops.add(node);
        }
        receipt.add("ops", ops);
        receipt.addProperty("stop", "decompiled");
        return receipt;
    }

    private JsonArray varnode(Varnode value) {
        JsonArray node = new JsonArray();
        if (value == null) {
            return node;
        }
        node.add(value.getAddress().getAddressSpace().getName());
        node.add(value.getOffset());
        node.add(value.getSize());
        if (value.getDef() != null) {
            node.add(value.getDef().getSeqnum().getTarget().getOffset());
            node.add(value.getDef().getSeqnum().getTime());
        }
        return node;
    }
}
