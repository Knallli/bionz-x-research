"""Compare retained MP4 sample tables with the host demuxer's packet timeline."""

import argparse
import json
from pathlib import Path
import subprocess

from project_paths import PROJECT_ROOT
from tools.research.libmpr_stock_media_files import Box, boxes, child, one, require, sha256, unpack


LEDGER = PROJECT_ROOT / "docs/libmpr-map/stock-media-timeline-audit.json"


def probe(path: Path, fields: str, *options: str) -> dict:
    return json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", *options,
        "-show_entries", fields, "-of", "json", str(path),
    ]))


def sample_extents(data: bytes, table: Box, count: int) -> list[tuple[int, int]]:
    chunks = child(data, table, b"stsc")
    row_count, = unpack(data, chunks, ">I", 4)
    runs = [unpack(data, chunks, ">III", 8 + row * 12) for row in range(row_count)]
    chunk_offsets = child(data, table, b"stco")
    offset_count, = unpack(data, chunk_offsets, ">I", 4)
    offsets = unpack(data, chunk_offsets, f">{offset_count}I", 8)
    sizes = child(data, table, b"stsz")
    require(unpack(data, sizes, ">II", 4) == (0, count), "Unexpected video sample-size layout")
    byte_counts = unpack(data, sizes, f">{count}I", 12)
    require(runs and runs[0][0] == 1 and runs[-1][0] <= offset_count and all(byte_counts),
            "Invalid chunk map or empty video sample")
    next_starts = [first for first, _, _ in runs[1:]] + [offset_count + 1]
    samples = []
    for (first, per_chunk, description), stop in zip(runs, next_starts, strict=True):
        require(first < stop and per_chunk > 0 and description == 1, "Invalid chunk run")
        for offset in offsets[first - 1:stop - 1]:
            first_sample = len(samples)
            require(first_sample + per_chunk <= count, "Chunk sample count exceeds stsz")
            for size in byte_counts[first_sample:first_sample + per_chunk]:
                samples.append((offset, size))
                offset += size
    require(len(samples) == count, "Chunk map does not account for every video sample")
    return samples


def stock_timeline(path: Path) -> dict:
    data = path.read_bytes()
    container = Box(b"file", 0, 0, len(data))
    mdat = child(data, container, b"mdat")
    movie = child(data, container, b"moov")
    track, media = one(
        (track, media) for track in boxes(data, movie) if track.kind == b"trak"
        if unpack(data, child(data, media := child(data, track, b"mdia"), b"hdlr"), ">4s", 8) == (b"vide",)
    )
    media_time = child(data, media, b"mdhd")
    require(unpack(data, media_time, ">I", 0) == (0,), "Expected version-zero mdhd")
    timescale, media_duration = unpack(data, media_time, ">II", 12)
    movie_header = child(data, movie, b"mvhd")
    require(unpack(data, movie_header, ">I", 0) == (0,), "Expected version-zero mvhd")
    movie_timescale, = unpack(data, movie_header, ">I", 12)
    edit = child(data, child(data, track, b"edts"), b"elst")
    version_flags, edit_count, segment, start, rate = unpack(data, edit, ">IIIiI", 0)
    require((version_flags, edit_count, rate) == (0, 1, 0x10000), "Unexpected edit shape")

    table = child(data, child(data, media, b"minf"), b"stbl")
    require(all(box.kind != b"ctts" for box in boxes(data, table)), "Unexpected composition offsets")
    timing = child(data, table, b"stts")
    timing_rows, count, delta = unpack(data, timing, ">III", 4)
    require((timescale, movie_timescale, timing_rows, delta, start) == (60000, 60000, 1, 1001, 1001),
            "Unexpected stock clock or edit")
    require(count in (30, 60, 90) and segment == media_duration == count * delta, "Unexpected video duration")
    extents = sample_extents(data, table, count)
    require(all(mdat.payload <= offset and offset + size <= mdat.end for offset, size in extents),
            "Video samples extend outside mdat")

    packets = probe(path, "packet=pos,size,pts,dts,duration,flags", "-show_packets")["packets"]
    require(len(packets) == count, "Host packet count differs")
    for index, ((offset, size), packet) in enumerate(zip(extents, packets, strict=True)):
        pts = index * delta - start
        require((int(packet["pos"]), int(packet["size"]), packet["pts"], packet["dts"], packet["duration"])
                == (offset, size, pts, pts, delta), "Host packet position, size or timestamp differs")
    sync = child(data, table, b"stss")
    sync_count, = unpack(data, sync, ">I", 4)
    require(unpack(data, sync, f">{sync_count}I", 8)
            == tuple(index for index, packet in enumerate(packets, 1) if "K" in packet["flags"]),
            "Host sync-sample selection differs")
    require("D" in packets[0]["flags"] and all("D" not in packet["flags"] for packet in packets[1:]),
            "Host discard flags differ from the expected edit")
    info = one(probe(path, "stream=codec_name,width,height,r_frame_rate,nb_frames")["streams"])
    require(info == {"codec_name": "h264", "width": 1920, "height": 1080,
                     "r_frame_rate": "60000/1001", "nb_frames": str(count)}, "Host stream metadata differs")
    payload = b"".join(data[offset:offset + size] for offset, size in extents)
    return {"sha256": sha256(data), "video_payload_sha256": sha256(payload),
            "video_sample_count": count, "first_video_payload_offset": extents[0][0], "video_payload_bytes": len(payload),
            "edit_list_offset": edit.start, "first_packet_pts": packets[0]["pts"], "host_discard_packets": 1,
            "sync_sample_count": sync_count}


def legacy_seed(root: Path) -> dict:
    source = root / "legacy-ifo-file"
    fixture = source / "legacy-generated.mp4"
    data = fixture.read_bytes()
    digest = sha256(data)
    require(digest == "01c17b7bd417bf4cecba3a8b70085f992a0cd3b950daadd278eae9b88a8ef211",
            "Unexpected legacy fixture identity")
    copies = {}
    for lane in ("stock-legacy-control", "stock-legacy-trace"):
        artifact = source / lane / "export/MP_ROOT/100ANV01/MAH00001.MP4"
        require(artifact.read_bytes() == data, "Legacy seed and exported MP4 differ")
        receipt = (source / lane / "receipt.json").read_bytes()
        require(json.loads(receipt)["fixture_sha256"] == digest, "Legacy fixture digest differs in receipt")
        copies[lane] = sha256(receipt)
    info = one(probe(fixture, "stream=codec_name,width,height,sample_aspect_ratio,display_aspect_ratio,"
                             "nb_frames,r_frame_rate")["streams"])
    require(info == {"codec_name": "h264", "width": 1440, "height": 1080, "sample_aspect_ratio": "1:1",
                     "display_aspect_ratio": "4:3", "r_frame_rate": "30000/1001", "nb_frames": "60"},
            "Unexpected host-seeded media metadata")
    return {"fixture_sha256": digest, "byte_count": len(data), "equal_export_copies": copies, "video": info}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Retained libmpr-goal80 artifacts")
    parser.add_argument("--check", action="store_true", help="Verify only the published set of retained files")
    args = parser.parse_args()
    root = args.root
    expected = json.loads(LEDGER.read_bytes()) if args.check else None
    files = [root / path for path in expected["stock_xavc_s"]] if args.check else sorted(
        root.glob("*/*/export*/PRIVATE/M4ROOT/CLIP/C0001.MP4")
    )
    require(files, "No retained stock media sets found")
    result = {"legacy_host_seed": legacy_seed(root),
              "stock_xavc_s": {str(path.relative_to(root)): stock_timeline(path) for path in files}}
    if args.check:
        require(result == expected, "The published timeline audit differs")
        print(f"E9890: {len(files)} stock MP4 timelines and two identical legacy exports")
    else:
        print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
