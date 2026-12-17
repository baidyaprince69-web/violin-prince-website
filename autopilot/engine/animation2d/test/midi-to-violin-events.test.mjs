import assert from "node:assert/strict";
import test from "node:test";
import { parseStandardMidiFile } from "../src/midi-to-violin-events.mjs";
import { importMidiFile } from "../tools/import-violin-midi.mjs";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";

function vlq(value) {
  let buffer = value & 0x7f;
  const bytes = [];
  while ((value >>= 7) > 0) {
    buffer <<= 8;
    buffer |= (value & 0x7f) | 0x80;
  }
  while (true) {
    bytes.push(buffer & 0xff);
    if (buffer & 0x80) buffer >>= 8;
    else break;
  }
  return Buffer.from(bytes);
}
function event(delta, ...bytes) {
  return Buffer.concat([vlq(delta), Buffer.from(bytes)]);
}
function meta(delta, type, payload = []) {
  const body = Buffer.from(payload);
  return Buffer.concat([vlq(delta), Buffer.from([0xff, type]), vlq(body.length), body]);
}
function chunk(id, payload) {
  const header = Buffer.alloc(8);
  header.write(id, 0, 4, "ascii");
  header.writeUInt32BE(payload.length, 4);
  return Buffer.concat([header, payload]);
}
function track(events) {
  return chunk("MTrk", Buffer.concat([...events, meta(0, 0x2f)]));
}
function midiFile({ format = 0, ppq = 480, tracks }) {
  const header = Buffer.alloc(14);
  header.write("MThd", 0, 4, "ascii");
  header.writeUInt32BE(6, 4);
  header.writeUInt16BE(format, 8);
  header.writeUInt16BE(tracks.length, 10);
  header.writeUInt16BE(ppq, 12);
  return Buffer.concat([header, ...tracks]);
}
function namedTrack(name, events) {
  return track([meta(0, 0x03, [...Buffer.from(name)]), ...events]);
}
function tempoEvent(delta, microsecondsPerQuarter) {
  return meta(delta, 0x51, [
    (microsecondsPerQuarter >> 16) & 0xff,
    (microsecondsPerQuarter >> 8) & 0xff,
    microsecondsPerQuarter & 0xff,
  ]);
}
function signatureEvent(delta, numerator, denominatorPower) {
  return meta(delta, 0x58, [numerator, denominatorPower, 24, 8]);
}
function oneNoteTrack({ name = "Violin", channelStatus = 0x90, note = 64, velocity = 90, startDelta = 0, length = 240 } = {}) {
  return namedTrack(name, [
    event(startDelta, channelStatus, note, velocity),
    event(length, 0x80 | (channelStatus & 0x0f), note, 0),
  ]);
}

test("format 0 MIDI note-on/off converts ticks to seconds and creates a beat grid", () => {
  const data = midiFile({
    tracks: [namedTrack("Violin", [
      tempoEvent(0, 500_000), signatureEvent(0, 4, 2),
      event(0, 0x90, 64, 90), event(240, 0x80, 64, 0),
      event(0, 0x90, 67, 88), event(240, 0x80, 67, 0),
    ])],
  });
  const result = parseStandardMidiFile(data, { sourceName: "practice.mid" });
  assert.equal(result.schema_version, 1);
  assert.equal(result.source, "midi:practice.mid");
  assert.equal(result.bpm, 120);
  assert.equal(result.midi_metadata.track_name, "Violin");
  assert.equal(result.midi_metadata.channel, 1);
  assert.deepEqual(result.note_events, [
    { time: 0, note: 64, velocity: 90, duration_seconds: 0.25 },
    { time: 0.25, note: 67, velocity: 88, duration_seconds: 0.25 },
  ]);
  assert.deepEqual(result.beat_times, [0, 0.5]);
  assert.deepEqual(result.downbeats, [0]);
});

test("format 1 merges tempo map from conductor track and requires melody track selection", () => {
  const conductor = track([
    tempoEvent(0, 600_000), signatureEvent(0, 3, 2),
    tempoEvent(480, 1_000_000), event(480, 0xff, 0x2f, 0),
  ]);
  const violin = namedTrack("Violin Lead", [
    event(0, 0x90, 69, 80), event(960, 0x80, 69, 0),
  ]);
  const piano = oneNoteTrack({ name: "Piano", note: 60 });
  const data = midiFile({ format: 1, tracks: [conductor, violin, piano] });
  assert.throws(() => parseStandardMidiFile(data), /2 note-bearing tracks/);
  const result = parseStandardMidiFile(data, { trackName: "Violin Lead" });
  assert.equal(result.bpm, 100);
  assert.deepEqual(result.note_events, [
    { time: 0, note: 69, velocity: 80, duration_seconds: 1.6 },
  ]);
  assert.deepEqual(result.beat_times, [0, 0.6, 1.6]);
  assert.deepEqual(result.downbeats, [0]);
  assert.equal(result.midi_metadata.tempo_change_count, 1);
});

test("tempo changes alter absolute tick-to-second conversion", () => {
  const data = midiFile({
    tracks: [namedTrack("Violin", [
      tempoEvent(0, 500_000),
      event(0, 0x90, 64, 90), event(960, 0x80, 64, 0),
      tempoEvent(0, 1_000_000), event(480, 0xff, 0x2f, 0),
    ])],
  });
  const result = parseStandardMidiFile(data);
  assert.equal(result.note_events[0].duration_seconds, 1);
  assert.deepEqual(result.beat_times, [0, 0.5, 1, 2]);
});

test("running status and velocity-zero note-off are parsed correctly", () => {
  const data = midiFile({
    tracks: [namedTrack("Violin", [
      tempoEvent(0, 500_000),
      event(0, 0x90, 64, 90), event(240, 64, 0),
      event(0, 67, 80), event(240, 67, 0),
    ])],
  });
  const result = parseStandardMidiFile(data);
  assert.equal(result.note_events.length, 2);
  assert.equal(result.note_events[1].note, 67);
  assert.equal(result.note_events[1].time, 0.25);
});

test("ambiguous channels require an explicit one-based channel selector", () => {
  const data = midiFile({
    tracks: [namedTrack("Violin", [
      tempoEvent(0, 500_000),
      event(0, 0x90, 64, 90), event(120, 0x80, 64, 0),
      event(0, 0x91, 67, 80), event(120, 0x81, 67, 0),
    ])],
  });
  assert.throws(() => parseStandardMidiFile(data), /2 note channels/);
  const result = parseStandardMidiFile(data, { channel: 2 });
  assert.equal(result.note_events.length, 1);
  assert.equal(result.note_events[0].note, 67);
  assert.equal(result.midi_metadata.channel, 2);
});

test("simultaneous chords are rejected unless highest-velocity simplification is explicit", () => {
  const data = midiFile({
    tracks: [namedTrack("Violin", [
      tempoEvent(0, 500_000),
      event(0, 0x90, 64, 80), event(0, 67, 100),
      event(240, 0x80, 64, 0), event(0, 0x80, 67, 0),
    ])],
  });
  assert.throws(() => parseStandardMidiFile(data), /simultaneous polyphonic notes/);
  const result = parseStandardMidiFile(data, { polyphonyPolicy: "highest-velocity" });
  assert.equal(result.note_events.length, 1);
  assert.equal(result.note_events[0].note, 67);
  assert.equal(result.midi_metadata.discarded_simultaneous_notes, 1);
});

test("overlapping legato notes are truncated at the next onset", () => {
  const data = midiFile({
    tracks: [namedTrack("Violin", [
      tempoEvent(0, 500_000),
      event(0, 0x90, 64, 80), event(360, 0x90, 67, 90),
      event(120, 0x80, 64, 0), event(120, 0x80, 67, 0),
    ])],
  });
  const result = parseStandardMidiFile(data);
  assert.equal(result.note_events[0].duration_seconds, 0.375);
  assert.equal(result.note_events[1].time, 0.375);
});

test("unsupported MIDI formats and SMPTE division fail clearly", () => {
  assert.throws(() => parseStandardMidiFile(midiFile({ format: 2, tracks: [track([])] })), /formats 0 and 1/);
  const smpte = midiFile({ tracks: [track([])] });
  smpte.writeUInt16BE(0xe728, 12);
  assert.throws(() => parseStandardMidiFile(smpte), /SMPTE time division/);
});

test("malformed header, chunk sizes and overlong VLQ fail without a partial sidecar", () => {
  assert.throws(() => parseStandardMidiFile(Buffer.from("not midi")), /too short|MThd/);
  const malformed = midiFile({ tracks: [chunk("MTrk", Buffer.from([0x80, 0x80, 0x80, 0x80, 0x00]))] });
  assert.throws(() => parseStandardMidiFile(malformed), /exceeds four bytes/);
});

test("CLI wrapper validates output sidecar before writing", async () => {
  const directory = await mkdtemp(path.join(os.tmpdir(), "vp-midi-import-"));
  try {
    const input = path.join(directory, "violin.mid");
    const output = path.join(directory, "violin.events.json");
    await writeFile(input, midiFile({ tracks: [oneNoteTrack()] }));
    const imported = await importMidiFile({ input, output });
    const written = JSON.parse(await readFile(output, "utf8"));
    assert.equal(imported.sidecar.note_events.length, 1);
    assert.equal(written.note_events[0].note, 64);
    assert.equal(written.midi_metadata.track_index, 0);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});


test("CLI accepts explicit track selection and prints a sidecar summary", async () => {
  const directory = await mkdtemp(path.join(os.tmpdir(), "vp-midi-cli-"));
  try {
    const input = path.join(directory, "practice.mid");
    const output = path.join(directory, "practice.events.json");
    const data = midiFile({
      format: 1,
      tracks: [
        namedTrack("Conductor", [tempoEvent(0, 500_000)]),
        oneNoteTrack({ name: "Violin", note: 64 }),
      ],
    });
    await writeFile(input, data);
    const cli = new URL("../tools/import-violin-midi.mjs", import.meta.url);
    const result = execFileSync(process.execPath, [
      cli.pathname, input, "--track-name", "Violin", "--channel", "1", "--output", output
    ], { encoding: "utf8" });
    assert.match(result, /Imported: practice\.mid/);
    assert.match(result, /Track: Violin/);
    const sidecar = JSON.parse(await readFile(output, "utf8"));
    assert.equal(sidecar.note_events[0].note, 64);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});


test("existing system violin arrangement round-trips through the MIDI importer", () => {
  const midiPath = new URL(
    "../3d-character-spike/assets/performance-events/builtin-sampled-violin-arrangement.mid",
    import.meta.url
  );
  const sidecarPath = new URL(
    "../3d-character-spike/assets/performance-events/builtin-sampled-violin-arrangement.json",
    import.meta.url
  );
  const imported = parseStandardMidiFile(readFileSync(midiPath), { sourceName: "builtin-sampled-violin-arrangement.mid" });
  const saved = JSON.parse(readFileSync(sidecarPath, "utf8"));
  assert.equal(imported.bpm, 80);
  assert.equal(imported.duration_seconds, 24);
  assert.equal(imported.note_events.length, 24);
  assert.deepEqual(imported.note_events, saved.note_events);
  assert.equal(imported.midi_metadata.mapped_first_position_notes, 18);
  assert.equal(imported.midi_metadata.open_string_notes, 6);
  assert.equal(imported.midi_metadata.unsupported_first_position_notes, 0);
  assert.equal(imported.midi_metadata.discarded_simultaneous_notes, 0);
});
