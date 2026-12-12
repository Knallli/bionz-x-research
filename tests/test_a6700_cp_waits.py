"""Hermetic tests for the CP RTOS decode of a6700_cp_waits (constructed memory, no rung)."""
import struct
import unittest

from tools.research import a6700_cp_waits as w
from tools.research import a6700_ram as ram


class FakeMem:
    def __init__(self):
        self.b = {}

    def put(self, addr, *words):
        for i, v in enumerate(words):
            for k, byte in enumerate(struct.pack("<I", v & 0xFFFFFFFF)):
                self.b[addr + 4 * i + k] = byte

    def read(self, addr, n):
        return bytes(self.b.get(addr + i, 0) for i in range(n))


def build():
    spec = w.load_spec()
    m = FakeMem()
    t, k, o = spec["task"], spec["kinds"], spec["osal"]
    m.put(t["max_id"], 3)
    tcbs = {1: 0x01A6C800, 2: 0x01A6C858, 3: 0x01A6C8B0}
    for tid, tcb in tcbs.items():
        m.put(t["tcb_array"] + tid * 4, tcb)
        m.put(0x00E8E0D4 + tid * 0x28 - 8 + 8, 0x00100001 + tid * 0x10, 20)  # tinib+8 entry, +0xC prio
        m.put(tcb + 0x08, 0x00E8E0D4 + tid * 0x28 - 8)
    flag_cb = 0x01A74A08
    for kind in k.values():
        m.put(kind["max_id"], 0)
    m.put(k["flg"]["max_id"], 0x47)
    m.put(k["flg"]["ptr_table"] + (0x47 - 1) * 4, flag_cb)
    m.put(flag_cb + 0x0C, 0x5)                      # flag pattern
    # task 1: event-flag wait on 0x47, pattern 0xFFFFF, mode 1
    m.put(tcbs[1] + 0x0C, 0x2A)
    m.put(tcbs[1] + 0x44, flag_cb, 0xFFFFF, 1, 0)
    # task 2: sleep inside osal_rcv_msg on queue 0x0C (waiter record on its stack)
    m.put(tcbs[2] + 0x0C, 0x0A)
    q, rec = 0x01D1A600, 0x02B11E00
    m.put(o["small_table"] + 0x0C * 4, q)
    m.put(q + o["q_waiters"], rec)
    m.put(rec, 0, 0, 0x00BCFBD1, 0x400, 0, 2)
    # task 3 stays dormant (state 0)
    return spec, m


class DecodeTest(unittest.TestCase):
    def test_tasks_and_objects(self):
        spec, m = build()
        tasks, objs, _ = w.decode_tasks(w.Mem(m.read), spec)
        by = {t.id: t for t in tasks}
        self.assertEqual(by[1].state_name, "wai_flg")
        self.assertEqual(by[1].obj, ("flg", 0x47))
        self.assertEqual(by[1].wdata[:2], (0xFFFFF, 1))
        self.assertEqual(by[1].entry, 0x00100010)
        self.assertEqual(by[2].kind, "slp")
        self.assertEqual(by[3].state_name, "dormant")
        self.assertEqual(objs[0x01A74A08].waiters, [1])
        self.assertEqual(objs[0x01A74A08].info["pattern"], 5)

    def test_osal_queue_waiter(self):
        spec, m = build()
        qs = w.osal_queues(w.Mem(m.read), spec)
        self.assertEqual(qs[0x0C]["waiters"], [2])
        self.assertEqual(qs[0x0C]["pending"], 0)

    def test_report_joins_coverage(self):
        spec, m = build()
        rep = w.build_report(w.Mem(m.read), spec, gic={0x7B: (0xFF, 0, 0, 0), 0x7C: (0, 0, 0, 0)},
                             signals=None, coverage={"functions": set(), "irqs": set(),
                                                     "source": "fixture"},
                             names=({}, {}), include_all=False)
        rows = {r["id"]: r for r in rep["tasks"]}
        self.assertEqual(rows[2]["wait"], {"kind": "osal", "qid": 0x0C})
        self.assertNotIn(3, rows)
        self.assertEqual([i["intid"] for i in rep["irqs"]], [0x7B])
        self.assertFalse(rep["irqs"][0]["raised"])

    def test_runnable_only_lists_state_1_tasks(self):
        spec, m = build()
        mem = w.Mem(m.read)
        tasks, _, _ = w.decode_tasks(mem, spec)
        tcb3 = next(t.tcb for t in tasks if t.id == 3)
        m.put(tcb3 + 0x0C, 0x01)                       # task 3 becomes runnable
        rep = w.build_report(mem, spec, gic=None, signals=None, coverage=None,
                             names=({}, {}), include_all=False, runnable_only=True)
        self.assertEqual([r["id"] for r in rep["tasks"]], [3])

    def test_gic_layout_from_vmdesc(self):
        st = {"vmsd_name": "arm_gic_irq_state", "fields": [
            {"name": n, "size": 1} for n in ("enabled", "pending", "active", "level", "model",
                                             "edge_trigger", "group")]}
        desc = {"devices": [{"name": "arm_gic", "version": 12, "fields": [
            {"name": "ctlr", "size": 4}, {"name": "cpu_ctlr", "array_len": 8, "size": 4},
            {"name": "irq_state", "array_len": 1020, "type": "struct", "struct": st, "size": 7}]}]}
        lay = w.gic_layout(desc)
        self.assertEqual((lay["irq_state"], lay["count"], lay["stride"]), (36, 1020, 7))
        st["fields"][0]["name"] = "other"
        with self.assertRaises(ram.RamError):
            w.gic_layout(desc)


if __name__ == "__main__":
    unittest.main()
