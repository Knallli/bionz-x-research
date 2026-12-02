"""E9451: the AP Backup key-table overlay builder, on a constructed fixture."""

import struct
import unittest

from tools.research import a6700_backup_keys_overlay as ov


def _unit(recs):
    n = len(recs)
    area = ov.HDR + n * ov.REC + ov.TRAILER
    body = struct.pack("<4sIIIII", b"BIN!", area, 1, area, 1, n * ov.REC) + b"".join(recs)
    return body + bytes(ov.ITEM_LEN - len(body))


def _rec(src_type, code):
    words = [0] * 16
    words[1] = src_type
    words[9] = code
    return struct.pack("<16I", *words)


def _fixture():
    a = [_rec(1, 0x100 + i) for i in range(ov.MAP_A_N)]
    b = [_rec(4 if i in ov.FRONT else 2, 0x200 + i) for i in range(ov.MAP_B_N)]
    img = bytearray(ov.MAP_B + ov.ITEM_LEN + 16)
    img[ov.MAP_A:ov.MAP_A + ov.ITEM_LEN] = _unit(a)
    img[ov.MAP_B:ov.MAP_B + ov.ITEM_LEN] = _unit(b)
    return bytes(img), a, b


class BackupKeysOverlayTest(unittest.TestCase):
    def test_composite_unit(self):
        src, a, b = _fixture()
        out = ov.build(src)
        self.assertEqual(len(out), len(src))
        recs = ov._unit(out, ov.MAP_A, ov.MAP_A_N + len(ov.FRONT))
        self.assertEqual(recs, a + [b[i] for i in ov.FRONT])
        # only the map A item changes; map B and the rest stay byte-identical
        self.assertEqual(out[:ov.MAP_A], src[:ov.MAP_A])
        self.assertEqual(out[ov.MAP_A + ov.ITEM_LEN:], src[ov.MAP_A + ov.ITEM_LEN:])

    def test_rejects_non_front_record(self):
        src, _, _ = _fixture()
        bad = bytearray(src)
        off = ov.MAP_B + ov.HDR + ov.FRONT[0] * ov.REC + 4
        bad[off:off + 4] = struct.pack("<I", 2)
        with self.assertRaises(SystemExit):
            ov.build(bytes(bad))

    def test_rejects_bad_header(self):
        src, _, _ = _fixture()
        bad = bytearray(src)
        bad[ov.MAP_A:ov.MAP_A + 4] = b"XXXX"
        with self.assertRaises(SystemExit):
            ov.build(bytes(bad))


if __name__ == "__main__":
    unittest.main()
