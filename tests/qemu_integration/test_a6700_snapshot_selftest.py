"""P4 snapshot smoke test on the tiny self-test guest (RUN_TERMINATION_PLAN section 6, P4).

Runs only with A6700_QEMU_TESTS=1; one QEMU at a time, a few seconds of host time each.  Per repeat:

  1. cold run to gate_b (reference: absolute event icount B)
  2. cold run to gate_a, savevm over QMP while paused at the stop, manifest written after QEMU exited
  3. new QEMU with -S -loadvm, manifest verified first, `cont`, run to gate_b

Acceptance: step 3 reaches gate_b at the same absolute icount B as step 1, which is the same offset since the load
point as in the cold run (B - stop icount of step 2), and the whole sequence is identical in both repeats.
A changed machine option or QEMU hash must refuse the load before QEMU starts.

Environment: A6700_QEMU_TESTS=1; A6700_RUNCTL_QBIN, A6700_RUNCTL_PLUGIN (default: newest of rc5, rc4 under
~/qemu-a6700-build and artifacts/a6700-boot/plugins/<id>/); A6700_SNAP_OUT (receipts, default
artifacts/tests/a6700_snapshot_selftest).  Needs qemu-img and clang (ARM target).
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
from runctl_harness import Qemu, run_to_stop  # noqa: E402
from tools.research import a6700_snapshot as snapshots  # noqa: E402

HOME = Path.home()
EXT = "dylib" if sys.platform == "darwin" else "so"


def _default_build() -> tuple[Path, Path]:
    for bid in ("rc5", "rc4"):
        q = HOME / f"qemu-a6700-build/{bid}/qemu-10.0.0/build/qemu-system-aarch64"
        for plug in (HOME / f"qemu-a6700-build/{bid}/plugins/libpc_gate_trace.{EXT}",
                     ROOT / f"artifacts/a6700-boot/plugins/{bid}/libpc_gate_trace.{EXT}"):
            if q.is_file() and plug.is_file():
                return q, plug
    return (HOME / "qemu-a6700-build/rc5/qemu-10.0.0/build/qemu-system-aarch64",
            ROOT / f"artifacts/a6700-boot/plugins/rc5/libpc_gate_trace.{EXT}")


_Q, _P = _default_build()
QBIN = Path(os.environ.get("A6700_RUNCTL_QBIN", _Q))
PLUGIN = Path(os.environ.get("A6700_RUNCTL_PLUGIN", _P))
OUT = Path(os.environ.get("A6700_SNAP_OUT", ROOT / "artifacts/tests/a6700_snapshot_selftest"))
ICOUNT = "shift=1,sleep=off"
GUARD_S = 120.0
TAG = "at-gate-a"


class QmpAdapter:
    """Gives the harness's QMP the ``command(name, args, timeout_s=)`` shape of a6700_timebase.QmpClient."""

    def __init__(self, q: Qemu):
        self.q = q

    def command(self, name, args=None, timeout_s=None):
        return self.q.cmd_qmp(name, **(args or {}))


def _load_build():
    spec = importlib.util.spec_from_file_location("runctl_guest_build", HERE / "guests" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@unittest.skipUnless(os.environ.get("A6700_QEMU_TESTS") == "1",
                     "real-QEMU receipts; set A6700_QEMU_TESTS=1 to run")
class SnapshotSelfTest(unittest.TestCase):
    results: dict = {}

    @classmethod
    def setUpClass(cls):
        if not QBIN.is_file() or not PLUGIN.is_file():
            raise unittest.SkipTest(f"patched QEMU/plugin missing: {QBIN} {PLUGIN}")
        if not shutil.which("qemu-img"):
            raise unittest.SkipTest("qemu-img not found")
        try:
            subprocess.run(["clang", "--target=armv7a-none-eabi", "-march=armv7-a", "-x", "assembler", "-c",
                            "/dev/null", "-o", "/dev/null"], check=True, capture_output=True)
        except Exception:
            raise unittest.SkipTest("clang with the ARM target is needed to assemble the guest")
        if OUT.exists():
            shutil.rmtree(OUT)
        OUT.mkdir(parents=True)
        cls.guest = _load_build().build_all(OUT / "guest")[""]
        cls.sym = cls.guest["syms"]

    @classmethod
    def tearDownClass(cls):
        (OUT / "results.json").write_text(json.dumps(cls.results, indent=1, sort_keys=True))

    # ------------------------------------------------------------------ helpers
    def gates(self, **kinds) -> str:
        return "".join(f"{label} abs {self.sym[label]:x} stop={kind}\n" for label, kind in kinds.items())

    def machine_opts(self) -> dict:
        return {"cp-image": self.guest["bin"], "cp-cores": 1, "runctl": "on", "runctl-until": "*"}

    def args(self, rd: Path, opts: dict, gates: str, extra=()) -> list[str]:
        rd.mkdir(parents=True, exist_ok=True)
        (rd / "gates.txt").write_text(gates)
        machine = "sony-a6700-cp," + ",".join(f"{k}={v}" for k, v in {**opts, "runctl-out": rd / "rc.jsonl"}.items())
        return ["-M", machine, "-smp", "1", "-display", "none", "-serial", f"file:{rd / 'uart.log'}",
                "-no-reboot", "-monitor", "none", "-icount", ICOUNT,
                "-plugin", f"{PLUGIN},gates={rd / 'gates.txt'},out={rd / 'plug.txt'}", *extra]

    def identity(self, opts: dict, machine_opts_override: str | None = None) -> dict:
        shown = machine_opts_override or ",".join(f"{k}={v}" for k, v in opts.items() if k != "runctl-out")
        return snapshots.collect_identity(
            machine="sony-a6700-cp", machine_opts=shown, icount=ICOUNT, qbin=QBIN,
            inputs={"cp-image": self.guest["bin"]}, plugin=PLUGIN)

    def one_run(self, rd: Path, gates: str, extra=(), save_tag: str | None = None, snapdir=None, identity=None):
        """Start QEMU, run to the runctl STOP; optionally savevm at the stop.  Returns (verdict, first_line)."""
        q = Qemu(str(QBIN), rd, self.args(rd, self.machine_opts(), gates, extra), guard_s=GUARD_S)
        try:
            self.assertEqual(run_to_stop(q), "STOP")
            v = q.verdict()
            v["replay_icount"] = int(q.cmd_qmp("query-replay").get("icount", 0))
            v["first_line"] = json.loads((rd / "rc.jsonl").read_text().splitlines()[0])
            if save_tag:
                state: dict = {}
                snapshots.make_on_final(v["event"]["name"], save_tag, state)(QmpAdapter(q), dict(v, final=True))
                self.assertTrue(state.get("saved"), state)
                q.cmd_qmp("quit")
                q.wait_exit()
                snapshots.finalize_manifest(state=state, snapdir=snapdir, identity=identity,
                                            verdict={"event": v["event"]}, parent=None)
                self.assertTrue(state.get("saved"), state)
                v["snapshot_state"] = {k: state[k] for k in ("manifest", "qcow2_bytes", "vm_state_bytes")}
        finally:
            q.stop()
        self.assertFalse(q.alive(), "QEMU still alive")
        return v

    def one_repeat(self, n: int) -> dict:
        s = self.sym
        base = OUT / f"repeat-{n}"
        snapdir = base / "snap"
        snapdir.mkdir(parents=True)
        subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", str(snapdir / snapshots.OVERLAY_NAME), "8M"],
                       check=True)
        drive = ["-drive", f"if=none,id=snapdrv,format=qcow2,file={snapdir / snapshots.OVERLAY_NAME}"]
        opts = self.machine_opts()
        ident = self.identity(opts)

        ref = self.one_run(base / "cold-gate-b", self.gates(gate_b="target"))
        at_a = self.one_run(base / "snap-gate-a", self.gates(gate_a="target"), drive, save_tag=TAG,
                            snapdir=snapdir, identity=ident)
        self.assertEqual(at_a["event"]["name"], "gate_a")

        # refusals: nothing may start (no QEMU here) when the run differs from the manifest
        with self.assertRaises(snapshots.SnapshotMismatch) as cm:
            snapshots.verify_for_load(snapdir, TAG, self.identity(opts, "cp-cores=2,runctl=on"))
        self.assertIn("machine_opts", str(cm.exception))
        manifest = snapshots.verify_for_load(snapdir, TAG, self.identity(opts))

        loaded = self.one_run(base / "load-gate-b", self.gates(gate_b="target"), drive + ["-loadvm", TAG])
        return {"ref": ref, "at_a": at_a, "loaded": loaded, "manifest": manifest, "snapdir": snapdir}

    @staticmethod
    def key(r: dict) -> dict:
        ref, a, ld, m = r["ref"], r["at_a"], r["loaded"], r["manifest"]
        e = ld["event"]
        return {
            "ref_event": (ref["verdict"], ref["event"]["name"], ref["event"]["pc"], ref["event"]["icount"],
                          ref["event"]["guest_ns"]),
            "snapshot_event": (a["verdict"], a["event"]["name"], a["event"]["pc"], a["event"]["icount"],
                               a["stop_icount"], a["stop_guest_ns"]),
            "manifest": (m["event"], m["guest_ns"], m["icount"], m["identity_sha256"]),
            "load_first_line": (ld["first_line"]["loaded_from_snapshot"], ld["first_line"]["guest_ns"],
                                ld["first_line"]["icount"]),
            "loaded_event": (ld["verdict"], e["name"], e["pc"], e["icount"], e["guest_ns"]),
            "since_load": (ld.get("event_since_start_ns"), ld["event"]["icount"] - ld["load_icount"]),
            "loaded_stop": (ld["stop_icount"], ld["stop_guest_ns"], ld["insns_after_event"]),
        }

    def test_snapshot_load_reaches_the_next_event_at_the_same_offset(self):
        keys = []
        for n in (1, 2):
            r = self.one_repeat(n)
            k = self.key(r)
            ref, a, ld = r["ref"], r["at_a"], r["loaded"]
            # the machine saw a load and rebased on the snapshot point
            self.assertTrue(ld["first_line"]["loaded_from_snapshot"], ld["first_line"])
            self.assertEqual(ld["first_line"]["icount"], a["stop_icount"])
            self.assertEqual(ld["first_line"]["guest_ns"], a["stop_guest_ns"])
            self.assertEqual(r["manifest"]["icount"], a["stop_icount"])
            # next event: same absolute position as the cold run ...
            self.assertEqual((ld["verdict"], ld["event"]["name"]), ("reached", "gate_b"))
            self.assertEqual(ld["event"]["icount"], ref["event"]["icount"])
            self.assertEqual(ld["event"]["pc"], ref["event"]["pc"])
            self.assertEqual(ld["event"]["guest_ns"], ref["event"]["guest_ns"])
            # ... and therefore the same offset since the load point as the cold run since gate_a's stop
            offset = ref["event"]["icount"] - a["stop_icount"]
            self.assertGreater(offset, 0)
            self.assertEqual(ld["event"]["icount"] - ld["load_icount"], offset)
            self.assertEqual(ld["event_since_start_ns"], ref["event"]["guest_ns"] - a["stop_guest_ns"])
            self.assertEqual(ld["load_icount"], a["stop_icount"])
            sizes = {"qcow2_bytes": os.stat(r["snapdir"] / snapshots.OVERLAY_NAME).st_size,
                     "vm_state_bytes": a["snapshot_state"]["vm_state_bytes"]}
            self.results[f"repeat-{n}"] = {"key": k, "offset_icount": offset, **sizes}
            keys.append(k)
        self.assertEqual(keys[0], keys[1], "the two repeats differ")


if __name__ == "__main__":
    unittest.main()
