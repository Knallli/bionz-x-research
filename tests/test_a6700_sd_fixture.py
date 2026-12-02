"""E9461: the synthetic ILCE-6700 SD card fixture is deterministic and holds the DCF tree."""
import hashlib
import io
import struct
import unittest
from pathlib import Path

from tools.research import a6700_sd_fixture as fx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "tests" / "a6700-sd-fixture" / "test-card-4g.img"


class SdFixtureTest(unittest.TestCase):
    def test_jpeg_is_baseline_test_pattern(self):
        from PIL import Image

        data = fx.make_jpeg(1)
        img = Image.open(io.BytesIO(data))
        self.assertEqual((img.format, img.size), ("JPEG", fx.SIZE))
        self.assertFalse(img.info.get("progressive"))
        self.assertEqual(img.getexif().get(0x0110), "TEST PATTERN")
        self.assertEqual(fx.make_jpeg(1), data)            # deterministic
        self.assertNotEqual(fx.make_jpeg(2), data)

    def test_image_matches_pin_and_has_dcf_tree(self):
        try:
            res = fx.build(OUT)
            self.assertEqual(res["sha256"], fx.IMAGE_SHA256)
            with OUT.open("rb") as f:
                mbr = f.read(512)
                lba = struct.unpack_from("<I", mbr, 446 + 8)[0]
                f.seek(lba * 512)
                bs = f.read(512)
                bps, spc, rsv, nfat = struct.unpack_from("<HBHB", bs, 11)
                fatsz, root = struct.unpack_from("<I", bs, 36)[0], struct.unpack_from("<I", bs, 44)[0]
                data = lba * 512 + (rsv + nfat * fatsz) * bps

                def entries(cluster):
                    f.seek(data + (cluster - 2) * spc * bps)
                    raw = f.read(spc * bps)
                    out = {}
                    for i in range(0, len(raw), 32):
                        e = raw[i:i + 32]
                        if e[0] == 0:
                            break
                        if e[0] == 0xE5 or e[11] == 0x0F:
                            continue
                        cl = struct.unpack_from("<H", e, 20)[0] << 16 | struct.unpack_from("<H", e, 26)[0]
                        out[e[:11].decode("latin1")] = (cl, struct.unpack_from("<I", e, 28)[0])
                    return out

                dcim = entries(entries(root)["DCIM       "][0])
                files = entries(dcim["100MSDCF   "][0])
            for n in (1, 2):
                self.assertEqual(files[f"DSC0000{n}JPG"][1], len(fx.make_jpeg(n)))
            self.assertEqual(sorted(res["jpegs"].values()),
                             sorted(hashlib.sha256(fx.make_jpeg(n)).hexdigest() for n in (1, 2)))
        finally:
            OUT.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
