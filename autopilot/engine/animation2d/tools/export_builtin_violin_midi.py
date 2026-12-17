#!/usr/bin/env python3
"""Export Violin Prince's built-in 24-second sampler arrangement as a Standard MIDI File."""
from __future__ import annotations
import argparse
import struct
import sys
from pathlib import Path
from typing import Any

ENGINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ENGINE))
from violin_sampler import BPM, SAMPLE_REVISION, _events  # noqa: E402

PPQ = 480
MICROSECONDS_PER_QUARTER = round(60_000_000 / BPM)
SEED_TEXT = "violin-prince-character-library-preview"


def _vlq(value: int) -> bytes:
    if not isinstance(value, int) or value < 0 or value > 0x0FFFFFFF:
        raise ValueError("MIDI variable-length delta must be within 0..0x0FFFFFFF.")
    buffer = value & 0x7F
    encoded = bytearray()
    while (value := value >> 7) > 0:
        buffer <<= 8
        buffer |= (value & 0x7F) | 0x80
    while True:
        encoded.append(buffer & 0xFF)
        if buffer & 0x80:
            buffer >>= 8
        else:
            break
    return bytes(encoded)


def build_builtin_violin_midi(seed_text: str = SEED_TEXT) -> tuple[bytes, dict[str, Any]]:
    """Build format-0 MIDI from the exact note sequence already used by violin_sampler."""
    if not isinstance(seed_text, str):
        raise TypeError("seed_text must be a string.")
    arranged = _events(seed_text)
    if len(arranged) < 4:
        raise ValueError("Built-in violin arrangement contains too few notes.")

    track_events: list[tuple[int, int, bytes]] = [
        (0, -4, b"\xff\x03\x06Violin"),
        (0, -3, b"\xff\x51\x03" + MICROSECONDS_PER_QUARTER.to_bytes(3, "big")),
        (0, -2, b"\xff\x58\x04\x04\x02\x18\x08"),
    ]
    total_beats = 0
    note_summary = []
    for note, velocity, start_beat, duration_beats in arranged:
        start_tick = int(start_beat) * PPQ
        end_tick = (int(start_beat) + int(duration_beats)) * PPQ
        if not 0 <= int(note) <= 127 or not 1 <= int(velocity) <= 127 or end_tick <= start_tick:
            raise ValueError("Built-in violin arrangement contains an invalid MIDI event.")
        track_events.append((start_tick, 1, bytes((0x90, int(note), int(velocity)))))
        track_events.append((end_tick, 0, bytes((0x80, int(note), 0))))
        total_beats = max(total_beats, int(start_beat) + int(duration_beats))
        note_summary.append({
            "note": int(note), "velocity": int(velocity),
            "start_beat": int(start_beat), "duration_beats": int(duration_beats)
        })

    if total_beats != 32:
        raise ValueError(f"Built-in violin phrase is {total_beats} beats; expected 32.")

    track_events.sort(key=lambda item: (item[0], item[1]))
    payload = bytearray()
    previous_tick = 0
    for tick, _priority, event_data in track_events:
        payload.extend(_vlq(tick - previous_tick))
        payload.extend(event_data)
        previous_tick = tick
    payload.extend(_vlq(total_beats * PPQ - previous_tick))
    payload.extend(b"\xff\x2f\x00")

    header = b"MThd" + struct.pack(">IHHH", 6, 0, 1, PPQ)
    chunk = b"MTrk" + struct.pack(">I", len(payload)) + bytes(payload)
    result = header + chunk
    return result, {
        "source": "violin_sampler._events",
        "sample_bank_revision": SAMPLE_REVISION,
        "seed_text": seed_text,
        "format": 0,
        "ppq": PPQ,
        "bpm": BPM,
        "duration_seconds": 32 * 60 / BPM,
        "note_count": len(note_summary),
        "total_beats": total_beats,
        "notes": note_summary,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Output Standard MIDI File path.")
    parser.add_argument("--seed-text", default=SEED_TEXT, help="Deterministic arrangement seed.")
    args = parser.parse_args()
    output = Path(args.output).expanduser()
    data, info = build_builtin_violin_midi(args.seed_text)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(data)
    print(
        f"Exported {info['note_count']} built-in violin MIDI notes "
        f"({info['bpm']} BPM, {info['total_beats']} beats, "
        f"{info['duration_seconds']:.2f}s) to {output}"
    )
    print(f"Source: {info['source']} (sample-bank revision {info['sample_bank_revision']})")


if __name__ == "__main__":
    main()
