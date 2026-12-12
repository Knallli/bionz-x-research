"""Verify retained ILCE-6400 stock media files using host bytes only."""

import argparse
from collections.abc import Iterator
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import struct
from xml.etree import ElementTree as XML


RUNS = {
    "E9838": (
        "mp4-multiplex/stock-muxer-trace", 90,
        "c1a0f080b4400a39eee4d069e0aec610d4ce74eb2108847c1708042579f0092b",
        "2ac08bac0ea0a1b74c65d715ae9f8ed97641dafcbd28fa39ee3fbeff7b4268a1",
        "727ae037b956133fac3e2795711031d7fa2fc953b4d2fa7f1929816d63319bc1",
    ),
    "E9845": (
        "e9845/stock-geometry-trace", 60,
        "20d6bb3975d9db0b646b7c0000b1c8a0fa5b2255c60a66045b2ed796c2875991",
        "0eff70b56c2f346504cec26ffb982b3d2e6f967ffa4d2f596bc3765cc23e2d62",
        "202763abbc4c094d8b48c2a5faa2b2db72b72a2911c245b134a0143d85bd3d35",
    ),
    "E9847": (
        "e9847/stock-sidecars-full-trace", 60,
        "967ab3c5e1d8fff9b4dcd2a9a3d6ff2267dc41a2d082afe9312a59bdfd5205df",
        "cbd3381bbf23c464073bea468ca143fbc8d9162af4377a9899d24d3d49dbc71a",
        "fc6e173f9a252fe176a807999e84582b273f993d859743934fa414dc4f5b94e6",
    ),
    "E9884": (
        "e9884/stock-fresh-profile", 30,
        "f267b026089bf1cd0f04e0496c1160665d5c2b19fe3b2c16f51bb5e6733c1bfe",
        "eab0a2d81ca8f50aba917306cd9bb699f8d9a72b35c6f61fb19c50a0ae8a8b9a",
        "e1731e67e48a4bd578a79e071c51eed7503b4b901ec22f26787970869186df1a",
    ),
}
AVCC_DIGEST = "980c1e0c8c0efb848250f086767516a9c89e00eb5090b1cade292bf9b68b26e5"


@dataclass(frozen=True)
class Box:
    kind: bytes
    start: int
    payload: int
    end: int


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def boxes(data: bytes, parent: Box, skip: int = 0) -> Iterator[Box]:
    position = parent.payload + skip
    while position < parent.end:
        size, kind = struct.unpack_from(">I4s", data, position)
        header = 8
        if size == 1:
            size, = struct.unpack_from(">Q", data, position + header)
            header = 16
        elif size == 0:
            size = parent.end - position
        require(header <= size <= parent.end - position, "Box overruns parent")
        yield Box(kind, position, position + header, position + size)
        position += size


def child(data: bytes, parent: Box, kind: bytes, skip: int = 0) -> Box:
    return one(box for box in boxes(data, parent, skip) if box.kind == kind)


def one(values):
    value, = values
    return value


def unpack(data: bytes, box: Box, fmt: str, offset: int) -> tuple:
    require(box.payload + offset + struct.calcsize(fmt) <= box.end, "Field overruns box")
    return struct.unpack_from(fmt, data, box.payload + offset)


def verify_run(root: Path, run: tuple) -> dict:
    relative, frame_count, *expected = run
    path = root / relative / "export" / "PRIVATE" / "M4ROOT"
    data = (path / "CLIP" / "C0001.MP4").read_bytes()
    clip = (path / "CLIP" / "C0001M01.XML").read_bytes()
    profile = (path / "MEDIAPRO.XML").read_bytes()
    digests = [sha256(blob) for blob in (data, clip, profile)]
    require(digests == expected, "Stock media identity mismatch")

    file_box = Box(b"file", 0, 0, len(data))
    movie = child(data, file_box, b"moov")
    tracks = (box for box in boxes(data, movie) if box.kind == b"trak")
    track, media = one(
        (track, media) for track in tracks
        if unpack(data, child(data, media := child(data, track, b"mdia"), b"hdlr"), ">4s", 8) == (b"vide",)
    )
    track_header = child(data, track, b"tkhd")
    display = unpack(data, track_header, ">II", track_header.end - track_header.payload - 8)
    require(display == (1920 << 16, 1080 << 16), "Unexpected display geometry")
    media_header = child(data, media, b"mdhd")
    version, = unpack(data, media_header, "B", 0)
    require(version == 0, "Unexpected media header version")
    timescale, duration = unpack(data, media_header, ">II", 12)
    table = child(data, child(data, media, b"minf"), b"stbl")
    description = child(data, table, b"stsd")
    avc = child(data, description, b"avc1", 8)
    coded = unpack(data, avc, ">HH", 24)
    require(coded == (1920, 1080), "Unexpected coded sample geometry")
    config = child(data, avc, b"avcC", 78)
    config_digest = sha256(data[config.payload:config.end])
    require(config_digest == AVCC_DIGEST, "AVC configuration differs")
    sizes = child(data, table, b"stsz")
    sample_count, = unpack(data, sizes, ">I", 8)
    times = child(data, table, b"stts")
    timing_entries, timing_samples, sample_duration = unpack(data, times, ">III", 4)
    require((timescale, duration, sample_count) == (60000, frame_count * 1001, frame_count), "Track timing differs")
    require((timing_entries, timing_samples, sample_duration) == (1, frame_count, 1001), "Sample timing differs")

    meta = child(data, file_box, b"meta")
    xml = child(data, meta, b"xml ", 4)
    xml_fullbox = data[xml.payload:xml.end]
    require(xml_fullbox == b"\x00" * 4 + clip + b"\x00", "Embedded XML differs from CLIP sidecar")
    clip_root = XML.fromstring(clip)
    material = one(XML.fromstring(profile).findall(".//{*}Material"))
    target = one(clip_root.findall("./{*}TargetMaterial"))
    require(len(target.attrib["umidRef"]) == 64 and material.attrib["umid"] == target.attrib["umidRef"], "Material UMID differs")
    clip_duration = int(one(clip_root.findall("./{*}Duration")).attrib["value"])
    require(clip_duration == int(material.attrib["dur"]) == frame_count, "Cross-file frame counts differ")
    clip_layout = one(clip_root.findall("./{*}VideoFormat/{*}VideoLayout")).attrib
    require((clip_layout["pixel"], clip_layout["numOfVerticalLine"]) == ("1920", "1080"), "Unexpected XML geometry")
    clip_fps = one(clip_root.findall("./{*}VideoFormat/{*}VideoFrame")).attrib["formatFps"]
    require(clip_layout["aspectRatio"] == material.attrib["aspectRatio"] == "16:9", "Cross-file aspect differs")
    require(clip_fps == material.attrib["fps"] == "59.94p", "Cross-file frame rate differs")
    require(material.attrib["uri"] == "./CLIP/C0001.MP4", "Material URI differs")
    return {
        "sha256": dict(zip(("mp4", "clip_xml", "mediapro_xml"), digests, strict=True)),
        "box_offsets": {b.kind.decode(): hex(b.start) for b in (track_header, description, avc, config, meta, xml)},
        "track_display_fixed_point": list(display), "coded_dimensions": list(coded),
        "avcc_payload_sha256": config_digest, "video_timescale": timescale, "video_duration_ticks": duration,
        "video_frame_count": frame_count, "embedded_clip_xml_bytes": len(clip), "embedded_xml_terminator_bytes": 1,
        "cross_file_aspect": "16:9", "cross_file_frame_rate": "59.94p", "identical_target_material_umid": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Path to the retained libmpr-goal80 artifact directory")
    root = parser.parse_args().root
    print(json.dumps({tag: verify_run(root, run) for tag, run in RUNS.items()}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
