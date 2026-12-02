# E9401 - ILCE-6700 M0 static: `view` vtable owner, `view::create_screen` caller chain, first screen `0x2cb` (scr0039_boot_presenter)

Date: 2026-12-01. Scope: M0 row of `docs/a6700-cp/NEXT_SESSION.md`; extends E9392 section 3 [U]. Static only, read-only Ghidra MCP queries on `/appFw.so` (project `a6700-appfw-full`, server pid 29729, port 8090). **No QEMU run, no camera, no Ghidra rename or save.** Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown.

Address convention: every address below is a **Ghidra address** (= ELF VA + `0x100000`, A6700_SESSION_SETUP 2.3). The E9392 text quotes the vtable slot as ELF VA `0x49faca8`; Ghidra address `0x04afaca8`. Task words `0x49fac88/0x49fac90` are ELF VAs: `0x04afac88/0x04afac90`.

## 1. Tools and identities

- Ghidra MCP 7.1.0 headless, language `AARCH64:LE:64:v8A` (variant ambiguity v8A/AppleSilicon noted by the server; the decodes below are plain AArch64 and unaffected [I]). Program `/appFw.so`, 93,477 functions (`get_function_count`).
- Map step: `knowledge_map query 49fac88` (no entry), `query create_screen` (C1042 only; read E9392 section 3). No other evidence consulted.
- Calls (exact): `get_functions(function=0x01a453d4, fields=signature,entry_point,body_end,decompiled_code,callers,callees)`; `read_memory(0x49fac70,96)` (wrong-convention control, see 2.1) and `read_memory(0x4afac88,96)`, `read_memory(0x4afac98,128)`; `get_xrefs_to(addresses=0x49fac88,...)` (0 refs, wrong convention) and `get_xrefs_to(0x4afac88,0x4afac90,0x4afaca8,0x1a453d4)`, `get_xrefs_to(0x4fdd380)`; `get_functions` with decompile/disassembly for `0x01a5ac54`, `0x01a5ad1c`, `0x027ad698`, `0x027cfaa4`, `0x027cfde8`, `0x027d10c8`, `0x027d0144`, `0x027ad73c`, `0x027d152c`, `0x027d1584`, `0x01a0ca5c`, `0x02774664`, `0x0264ea78`, `0x027744a8`, `0x0264e148`; `read_memory(0x45ca518,440)`, `read_memory(0x45d9ae0,88)`.
- Not done: `search_instructions(mnemonic=add, operand_pattern=0xc98 / 0xc88)` over the whole program timed out twice (server request timeout, no result). `search_byte_patterns` for the 8-byte word `98 ac af 04 00 00 00 00` found no match (a relocated pointer is not stored as a plain word in the file image). The reference set below therefore comes from Ghidra xrefs to the vtable symbol and its GOT slot, not from an ADRP/ADD sweep [see 3.2 limits].

## 2. Findings

### 2.1 The `view` vtable

- [O] Ghidra `0x04afac88`: `00..00` (offset-to-top), `0x04afac70` (type-info word at `+8`), then function pointers from `0x04afac98`: `+0x00 0x01a45204`, `+0x08 0x01a45c0c`, `+0x10 0x01a453d4` (= `view::create_screen`), `+0x18 0x01a45208`, `+0x20 0x01a5b214`, `+0x28 0x01a4527c`, `+0x30 0x01a452f8`, `+0x38 0x01a45300`, `+0x40 0x01a4538c`, `+0x48 0x01a453b0`. **vptr = vtable + 16 = `0x04afac98`**; the `create_screen` slot is `vptr + 0x10 = 0x04afaca8`, and xrefs to `0x01a453d4` list exactly that data word (one reference).
- [O] Reading the same offsets with the wrong convention (`0x049fac88`) returns an unrelated table (`0x13a18cd3, 0x7d ...`); the E9392 `0x49faca8` is ELF VA only.
- [O] `get_xrefs_to(0x04afac88)` has one reference: DATA from `0x04fdd380`. `get_xrefs_to(0x04fdd380)` has one reference: READ at `0x01a5ac7c` in `FUN_01a5ac54`. `0x04afac90` and `0x04afaca8`-slot-address have no references; `0x04afac90` is the type-info slot, not a separate vtable [I].
- [O] The only constructor of this vtable is **`FUN_01a5ac54`** (size 200): `adrp x0,0x4fdd000; ldr x0,[x0,#0x380]` (GOT slot holding `0x04afac88`), `add x0,x0,#0x10`, `str x0,[x19]` (stores vptr into `this`), `stp w1,w2,[x19,#8]` (view index and a second int), then a loop of `bl 0x01ab8868` over 0x3e8 + stride-0x18 slots and per-slot init from `DAT_08444380/88`. Four instances only, built once in a guarded static initialiser:
  - [O] `FUN_01a5ad1c` = `view_get_instance(size_t)` (assert text `cons/view.cpp:0xb9`, "i_view& view_get_instance(size_t)"): `FUN_01a5ac54(&DAT_055f85d0,0,...)`, `(&DAT_06188620,1,...)`, `(&DAT_06d18670,2,...)`, `(&DAT_078a86c0,3,...)`; indexes above 3 abort. Its single caller is `FUN_027ad698`.
- [I] The class named by the assert strings is `view` (`cons/view.cpp`); `i_view` is its interface; the four instances are the four display layers `display_layer_id_t` 0..3 (the presenter switch below uses `param_4` 0..3 for the same index) [I, naming only].

### 2.2 `view::create_screen` (`FUN_01a453d4`, size 2104, body end `0x01a45c0b`)

- [O] Signature from assert text: `virtual void view::create_screen(int, const ds_create_screen_param*, size_t)` (`cons/view.cpp:0x10e/0x112`). Decompile parameters: `(view *this, int screen_id, ds_create_screen_param *params, size_t count)`.
- [O] It resets a 1000-entry per-layer index table, asserts `count < 1000` and that each target slot `this+0xa05e00+i*8` is empty, then for each of `count` 0x60-byte parameter records creates a widget through one of two factory tables (`PTR_FUN_0459a430[type]` or, when record byte `+0x58 != 0`, `PTR_FUN_0459a848[type]`), copies the widget handle, and applies per-widget-type setup keyed on the type-info pointer (`DAT_08444370`, `08443b90`, `08444360`, `08443d80`, `08443cd0`, `08444350`, `08444390`, `08444240`, `08444250`, `08443db0/f80/dc0/dd0`, `08444010`, ...). It has no model-value read and no wait: **it is a synchronous widget builder** [I from the decompile, no runtime receipt].
- [O] Callers: none by xref (virtual). Found by decoding callers of the dispatch below, not by xref.

### 2.3 Who calls the virtual `create_screen` (H24 resolved statically)

- [O] `FUN_027ad73c` (76 B) and `FUN_027ad698` (164 B) are the two screen-instantiation helpers of `presenter_controller_manager` (`cons/presenter_controller_manager.cpp`; assert names `open_screen_ii`, `close_screen_ii`, `close_screen_i`, `process_event`). Both index a global screen table `PTR_FUN_045ca518[screen_id * 0xb]` (stride 0x58, up to `0x42b` ids; `0x42b` = "none"):
  - `FUN_027ad73c(mgr, id)`: tail-calls table entry `+0x08` = the **controller factory** (`ctrl = factory(storage, mgr, ...)`).
  - `FUN_027ad698(mgr, id)`: calls `FUN_01a5ad1c(table[id].+0x10)` to get the `view` instance, then tail-calls table entry `+0x00` = the **presenter factory** with `(storage, view, ...)`.
  - [O] Layout of one 0x58-byte table row (from `0x045d9ae0`, id `0x2cb`): `+0x00` presenter ctor, `+0x08` controller ctor, `+0x10` layer/`view` index, `+0x14` level, `+0x18`..., `+0x1c` flag byte, `+0x20` own id, `+0x24..` order/flags, `+0x38` sound id [field names I; offsets O].
- [O] The presenter constructor of the first screen (see 2.4), `FUN_027744a8`, ends with `(**(vtbl of view*)+0x10)(view, ds_screen_id, &PTR_DAT_051bf030, 0x1c)`: a **virtual call at vtable offset `+0x10` on the `i_view` = `view::create_screen`** (record count `0x1c`). So the virtual `create_screen` call is made from each presenter constructor, which is why xrefs see no caller [I; the instruction was read in the decompile as `(**(code **)(*(long *)param_1[1] + 0x10))`].

### 2.4 The first screen: id `0x2cb`

- [O] Frame loop `FUN_01a0ca5c` (caller `FUN_01a0a318`): first iteration (`bVar2 == true`, `cVar5 == 0`) calls `FUN_01a0c904` (message poll with 0 timeout-ish arg) and then, because `bVar2` is true, jumps to `LAB_01a0cc04`: `FUN_02eee024(...)`, **`FUN_027d152c(mgr = param_1+0x718)`**, `FUN_01a094f4`, `FUN_01a09888`. The branch condition is only "first iteration"; it does not read a boot or model flag [O, consistent with E9392 3(a)].
- [O] `FUN_027d152c` (88 B): `FUN_027ae7e0()`; sets prev = `0x42b`, cur = `0x42b`, **target screen = `0x2cb`**; calls `FUN_027d10c8(mgr, &cur, &target, &prev, 0, 1, 0)` (`open_screen_i`), then `FUN_027ae894(mgr)`. The only caller is the frame loop.
- [O] `FUN_027d10c8` (open) -> `FUN_027cfaa4` (`open_screen_ii`, asserts at lines `0x587`/`0x592`) which, for the target id: closes any previous controller/presenters of the same layer, builds the controller with `FUN_027ad73c` (calls `controller->vfunc+0x10(ctrl, &screen_id)` = open) and the presenter with `FUN_027ad698`.
- [O] Table row `0x2cb` (`0x045d9ae0`): presenter ctor `0x02774664` (thin wrapper, null-check then `FUN_027744a8`), controller ctor `0x0264ea78` (wrapper to `FUN_0264e148`), layer index 0, level 0, own id `0x2cb`.
- [O] `FUN_027744a8` assert text names the class: **`scr0039_boot_presenter::scr0039_boot_presenter(i_view&, i_caution_resource_getter&, display_layer_id_t, ds_screen_id)`** (`cons/create_presenter_prop.h:0x54`; layer switch 0..3, other values abort). It then issues the `create_screen` call of 2.3. `FUN_0264e148` (controller, 2352 B) builds 42 sub-presenters/aggregated state objects for screen `0x2cb` (`FUN_02373330` ... `FUN_023b88fc`, each given id `0x2cb`) and stores the manager pointers; it reads no model value in its body.
- [I] Screen id `0x2cb` is the **boot screen** (`scr0039`). Its construction is reached from the frame loop's first iteration without any `run_i` dependency visible in the call chain; the content of its widgets (and whether they draw non-clear pixels) is decided later by model values and events, see 2.5.

### 2.5 Event path after the boot screen opens (what can still hold the first content frame)

- [O] `FUN_027d1584` (`process_event`, 2860 B) is the event dispatcher; the frame loop calls it for message type 5 (`ds_event` type 2), `FUN_027d20b0` for types 2/other, `FUN_027d24ac` (type 3), `FUN_027d2568` (type 4), `FUN_027d24e4` (type 6) and `FUN_027d230c` for the direct-key case (`local_2d0 == 0x26c` special-cased). The loop only runs the dispatchers when `FUN_01a0c904` returns a message; with no input events it falls to `LAB_01a0cce0`, where the per-frame redraw (`FUN_01a0ca18 != 2`, then the timed `FUN_01a0bb94` frame counter, tick `0x62f5` us = 25,333 us) is entered.
- [O] `process_event` forwards to the active controllers' virtual event handlers (`vfunc +0x78/+0x80/+0x88`), forwards event type 3 payloads in a range (`0x100003b`..`0x100003d`, `0x10000c1`) through `FUN_027cde0c`/`FUN_0371a9d4`, and after handling re-opens queued screens with `FUN_027d10c8`. It publishes the active screen id into the model (`FUN_0371810c(0, 0x12cb, ...)` + `FUN_02e0d52c(0x12cb)`), so model id `0x12cb` carries "current screen" [O].
- [U] Which event or model change moves the boot screen `0x2cb` to the first screen with content (the A6400 `DefRootView` analogue). The decode shows only the open and the boot presenter's `create_screen`; the *state change* that follows (timeout, model value, or `FUN_03237150` flag) is in the 42 sub-presenters and the `FUN_01a0bb94` per-frame path, not decoded here.

## 3. Ordered gate list for M0 (extends E9392 section 2)

All gates are static reading [I]; none was observed at runtime. Ghidra addresses.

1. **G1 (before the frame loop).** `run_i` is *not* a prerequisite of the first screen open. The frame loop `FUN_01a0ca5c` (from `FUN_01a0a318`) needs `ux::gfxeng::GraphicsEngine::processSystemMessage()` to return true (`cVar3 != 0`), the GraphicsEngine, and the registration `FUN_01a09ba0(..., FUN_01a0b558)` and `FUN_02de6510(0x1000081)` posts (as in `appfw-gui-gate`, E9392 3(a)).
2. **G2 (first iteration).** `FUN_01a0c904` message poll returns (any result; event or none). The first-iteration flag then calls `FUN_027d152c`.
3. **G3 (`FUN_027d152c`).** `FUN_027ae7e0()` pre-hook, then `open_screen_i(0x42b, 0x2cb, 0x42b)`. No model id read in these helpers.
4. **G4 (`open_screen_ii` `FUN_027cfaa4`).** `FUN_027d0144` / `FUN_027cfde8` closes previous layers (none at boot); table row `0x2cb` selected (`0x045d9ae0`): view singleton index 0 (`FUN_01a5ad1c(0)` builds the four `view` instances through the guarded static init: needs `__cxa_guard_acquire` success only).
5. **G5 (controller).** `FUN_027ad73c(mgr, 0x2cb)` -> `FUN_0264ea78` -> `FUN_0264e148`: 42 sub-presenter constructors, then `FUN_01cf3708`, `FUN_02285d08`, and a virtual call through the manager object `param_1[0x2392] + 0x38`.
6. **G6 (presenter).** `FUN_027ad698(mgr, 0x2cb)` -> `FUN_02774664` -> `FUN_027744a8` (`scr0039_boot_presenter`): `view` index must be 0..3, needs the `i_caution_resource_getter` (`FUN_024a95e8..FUN_028f6808` sequence) and ends with the virtual **`view::create_screen` (`FUN_01a453d4`)**, `vptr+0x10 = 0x04afaca8`, count `0x1c` records, widgets created through factory tables `0x0459a430`/`0x0459a848`.
7. **G7 (post-open).** `FUN_027d10c8` tail: `FUN_027cf444`, `FUN_027aed98`, `FUN_027ae894`; this is the earliest point at which the boot screen's widgets can be drawn by the frame redraw `FUN_01a0bb94`.
8. **G8 (open, [U]).** The condition that leaves screen `0x2cb` for the first non-boot screen is not decoded. The only decoded channel from the boot sequence to the UI remains the model id notifications of E9392 section 2 (`FUN_0371810c`/`FUN_02e0d52c`: ids `0x195`, `0x598`, `0x11ad`, `0x1a75..`) and the final `FUN_03237150` flag; their link to `0x2cb`'s sub-presenters is [U].

Effect on E9392 C1042: the cheapest next decode named there (the virtual `create_screen` caller) is done; the answer is that `create_screen` is called from the presenter constructors and the first presenter is the boot screen `0x2cb`, opened by the frame loop itself.

## 4. Limits, failures, next boundary

- Failures preserved: the two whole-program `search_instructions` calls timed out (no data); `search_byte_patterns` for the raw vptr word returned no match (expected for relocated data). Reference completeness for `0x04afac98` therefore rests on Ghidra's xref to `0x04afac88` and to GOT slot `0x04fdd380` (one reader), not on a full ADRP+ADD sweep. A second, differently-addressed load of the vtable (direct ADRP+ADD instead of the GOT) is not excluded [U]. Offline Capstone cross-check over the file image was not run.
- Assumption [A]: the four `view` instances are the four display layers; naming from the `display_layer_id_t` switch only.
- No runtime receipt: confirming that `0x2cb` is the first screen needs the log-only observation of `FUN_027d152c` (`0x027d152c`) in an observer-free run, e.g. by the guest `fps=` / `scr0039` text, or by the `draws.jsonl` timeline (E9392) compared with the UART `[SEQ]` lines.
- Next boundary: decode the 42 sub-presenters' model reads (`FUN_02373330`...) for screen `0x2cb`, `FUN_01a0bb94` (per-frame redraw) and the writer of `FUN_03237150` to find the event that ends the boot screen; then map that event to the `run_i` model ids.
