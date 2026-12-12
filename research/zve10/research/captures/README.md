# Local captures

Frame payloads and generated capture images remain local under the ignore rules. JSON summaries, Markdown notes and TSV measurements can be reviewed in Git.

The existing session summaries retain the labels supplied by the capture tools. A requested format or nonzero byte count alone does not establish sensor Bayer content or successful sustained delivery.

The [artifact audit](../../docs/archive/ARTIFACT_AUDIT_20261118.json) records file sizes and SHA-256 identities from the housekeeping pass. Curated evidence belongs with a dated report under research/firmware/evidence.

## 1080p host capture accounting

| Archived summary | Duration (s) | Reported host frames | Reported host fps | Reported host throughput (MiB/s) |
| --- | ---: | ---: | ---: | ---: |
| [test_stream_01](test_stream_01/session_summary.json) | 12.124 | 10 | 0.82 | 4.89 |
| [test_stream_v45](test_stream_v45/session_summary.json) | 12.059 | 10 | 0.83 | 4.92 |
| [test_stream_v46](test_stream_v46/session_summary.json) | 12.112 | 10 | 0.83 | 4.90 |
| [Firmware frame demo](../firmware/zve10-session-2026-11/1080p-frame-demo-summary.json) | 12.112 | 10 | 0.83 | 4.90 |

Each summary displays the YUY2 preset size of 4,147,200 bytes per frame and a total of 62,208,000 bytes. Ten 1920×1080 YUY2 frames would total 41,472,000 bytes. The OpenCV receiver sets `frame_size_bytes` from the preset, increments `total_frames` per successful read, and adds `len(frame.tobytes())` to `total_bytes`. Ten decoded BGR24 frames at 6,220,800 bytes each would match the total exactly. The archived v46 demo notes record this size for a saved frame. The raw capture files are unavailable for rechecking all decoded frames or their layout. [Receiver source](../firmware/usb3_24fps_transport/host_usb3_receiver.py) · [Archived v46 frame demo](../firmware/zve10-session-2026-11/README.md#1080p-host-frame-demo).

The recorded rates divide reported bytes by elapsed seconds and by 1,048,576, so the legacy `average_throughput_mb_s` field is in MiB/s. These are host-side figures. The receipts mark the 24 fps target unsuccessful, and wire format, negotiated USB speed, and sensor frame delivery remain unverified.
