#!/usr/bin/env node
import { readFile, mkdir, writeFile, rename, unlink } from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { normalizeViolinPerformanceTimeline } from "../src/violin-fingering.mjs";
import { parseStandardMidiFile } from "../src/midi-to-violin-events.mjs";

const MAX_MIDI_FILE_BYTES = 64 * 1024 * 1024;

function usage() {
  return [
    "Import a Standard MIDI File into Violin Prince's event-sidecar JSON.",
    "",
    "Usage:",
    "  node tools/import-violin-midi.mjs <input.mid> --output <events.json> [options]",
    "",
    "Options:",
    "  --output <file>              Required output JSON path.",
    "  --track-index <n>            Zero-based MIDI track index.",
    "  --track-name <name>           Exact MIDI track name.",
    "  --channel <1..16>             MIDI channel (one-based).",
    "  --polyphony <policy>          reject (default) or highest-velocity.",
    "  --help                        Show this help.",
    "",
    "Files with multiple note-bearing tracks or channels require explicit selection.",
    "Simultaneous chords are rejected unless highest-velocity simplification is chosen.",
    ""
  ].join("\n");
}

function parseArgs(argv) {
  const options = {};
  const positional = [];
  for (let index = 0; index < argv.length; index += 1) {
    const value = argv[index];
    if (value === "--help" || value === "-h") return { help: true };
    if (!value.startsWith("--")) {
      positional.push(value);
      continue;
    }
    const next = argv[index + 1];
    if (next === undefined || next.startsWith("--")) throw new Error("Missing value for " + value + ".");
    index += 1;
    switch (value) {
      case "--output":
        options.output = next;
        break;
      case "--track-index":
        options.trackIndex = Number(next);
        if (!Number.isInteger(options.trackIndex) || options.trackIndex < 0) {
          throw new Error("--track-index must be a zero-based non-negative integer.");
        }
        break;
      case "--track-name":
        options.trackName = next;
        break;
      case "--channel":
        options.channel = Number(next);
        if (!Number.isInteger(options.channel) || options.channel < 1 || options.channel > 16) {
          throw new Error("--channel must be 1..16.");
        }
        break;
      case "--polyphony":
        if (!["reject", "highest-velocity"].includes(next)) {
          throw new Error("--polyphony must be reject or highest-velocity.");
        }
        options.polyphonyPolicy = next;
        break;
      default:
        throw new Error("Unknown option: " + value + ".");
    }
  }
  if (positional.length !== 1) throw new Error("Provide exactly one input .mid file.");
  if (!options.output) throw new Error("--output is required.");
  options.input = positional[0];
  if (options.trackIndex !== undefined && options.trackName !== undefined) {
    throw new Error("Choose only one of --track-index or --track-name.");
  }
  return options;
}

export async function importMidiFile(options) {
  const inputPath = path.resolve(options.input);
  const outputPath = path.resolve(options.output);
  if (inputPath === outputPath) throw new Error("Input MIDI and output JSON paths must be different.");
  const file = await readFile(inputPath);
  if (file.length > MAX_MIDI_FILE_BYTES) throw new Error("MIDI file exceeds the 64 MiB import limit.");
  const sidecar = parseStandardMidiFile(file, {
    trackIndex: options.trackIndex,
    trackName: options.trackName,
    channel: options.channel,
    polyphonyPolicy: options.polyphonyPolicy,
    sourceName: path.basename(inputPath),
  });
  const normalized = normalizeViolinPerformanceTimeline(sidecar, { duration: sidecar.duration_seconds });
  if (normalized.note_events.length !== sidecar.note_events.length ||
      normalized.beat_times.length < 2 || normalized.timing_status !== "beat_synchronized") {
    throw new Error("Imported MIDI timeline failed the renderer's sidecar validation.");
  }

  await mkdir(path.dirname(outputPath), { recursive: true });
  const temporary = outputPath + "." + process.pid + ".tmp";
  try {
    await writeFile(temporary, JSON.stringify(sidecar, null, 2) + "\n", { flag: "wx" });
    await rename(temporary, outputPath);
  } finally {
    await unlink(temporary).catch(() => {});
  }
  return { sidecar, outputPath };
}

async function main() {
  try {
    const options = parseArgs(process.argv.slice(2));
    if (options.help) {
      process.stdout.write(usage());
      return;
    }
    const result = await importMidiFile(options);
    const sidecar = result.sidecar;
    const metadata = sidecar.midi_metadata;
    process.stdout.write([
      "Imported: " + path.basename(options.input),
      "Output: " + result.outputPath,
      "Track: " + (metadata.track_name || metadata.track_label) + " (index " + metadata.track_index + ")",
      "Channel: " + metadata.channel,
      "Notes: " + sidecar.note_events.length,
      "BPM: " + sidecar.bpm + "; duration: " + sidecar.duration_seconds + "s",
      "First-position: " + metadata.mapped_first_position_notes +
        "; open strings: " + metadata.open_string_notes +
        "; unsupported: " + metadata.unsupported_first_position_notes,
      "Simultaneous notes discarded: " + metadata.discarded_simultaneous_notes,
      ""
    ].join("\n"));
  } catch (error) {
    process.stderr.write("MIDI import failed: " + error.message + "\n");
    process.exitCode = 1;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  await main();
}
