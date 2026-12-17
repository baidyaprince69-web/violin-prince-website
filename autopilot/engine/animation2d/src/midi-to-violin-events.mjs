import { mapViolinFirstPositionPitch } from "./violin-fingering.mjs";

const MAX_SECONDS = 600;
const MAX_TRACKS = 256;
const MAX_TRACK_EVENTS = 2_000_000;
const DEFAULT_TEMPO_US = 500_000;

function fail(message) {
  throw new Error("MIDI import: " + message);
}

function asBytes(input) {
  if (input instanceof Uint8Array) return input;
  if (input instanceof ArrayBuffer) return new Uint8Array(input);
  if (ArrayBuffer.isView(input)) return new Uint8Array(input.buffer, input.byteOffset, input.byteLength);
  fail("input must be a Buffer, Uint8Array or ArrayBuffer.");
}

function readU16(data, offset) {
  if (offset + 2 > data.length) fail("truncated 16-bit field.");
  return data[offset] * 256 + data[offset + 1];
}

function readU32(data, offset) {
  if (offset + 4 > data.length) fail("truncated 32-bit field.");
  return data[offset] * 0x1000000 + data[offset + 1] * 0x10000 +
    data[offset + 2] * 0x100 + data[offset + 3];
}

function readVlq(data, cursor, limit) {
  let value = 0;
  let count = 0;
  while (true) {
    if (cursor.offset >= limit) fail("truncated variable-length quantity.");
    const byte = data[cursor.offset++];
    count += 1;
    if (count > 4) fail("variable-length quantity exceeds four bytes.");
    value = value * 128 + (byte & 0x7f);
    if (!Number.isSafeInteger(value)) fail("variable-length quantity overflow.");
    if ((byte & 0x80) === 0) return value;
  }
}

function decodeTrackName(bytes) {
  return new TextDecoder("utf-8", { fatal: false }).decode(bytes).replace(/\0+$/u, "").trim();
}

function parseTrack(data, start, length, trackIndex) {
  const limit = start + length;
  if (limit > data.length) fail("track " + trackIndex + " extends beyond the file.");
  let offset = start;
  let tick = 0;
  let runningStatus = null;
  let eventOrder = 0;
  let trackName = "";
  let endTick = 0;
  const noteEvents = [];
  const openNotes = new Map();
  const channels = new Set();
  const tempos = [];
  const timeSignatures = [];

  while (offset < limit) {
    if (eventOrder >= MAX_TRACK_EVENTS) fail("track " + trackIndex + " exceeds the event limit.");
    const cursor = { offset };
    tick += readVlq(data, cursor, limit);
    offset = cursor.offset;
    if (!Number.isSafeInteger(tick)) fail("track " + trackIndex + " tick counter overflow.");
    if (offset >= limit) fail("track " + trackIndex + " ends before an event status byte.");

    let status = data[offset];
    if (status & 0x80) {
      offset += 1;
      if (status >= 0x80 && status <= 0xef) runningStatus = status;
      else runningStatus = null;
    } else {
      if (runningStatus === null) fail("track " + trackIndex + " uses running status without a prior channel status.");
      status = runningStatus;
    }
    eventOrder += 1;

    if (status === 0xff) {
      if (offset >= limit) fail("truncated meta event.");
      const metaType = data[offset++];
      const metaCursor = { offset };
      const size = readVlq(data, metaCursor, limit);
      offset = metaCursor.offset;
      if (offset + size > limit) fail("meta event payload extends beyond its track.");
      const payload = data.subarray(offset, offset + size);
      offset += size;

      if (metaType === 0x03) {
        trackName = decodeTrackName(payload);
      } else if (metaType === 0x51) {
        if (size !== 3) fail("tempo meta event must contain exactly three bytes.");
        const microsecondsPerQuarter = payload[0] * 65536 + payload[1] * 256 + payload[2];
        if (microsecondsPerQuarter <= 0) fail("tempo meta event has a zero duration.");
        tempos.push({ tick, microsecondsPerQuarter, trackIndex, eventOrder });
      } else if (metaType === 0x58) {
        if (size < 4) fail("time-signature meta event must contain at least four bytes.");
        const numerator = payload[0];
        const denominatorPower = payload[1];
        if (numerator < 1 || numerator > 32 || denominatorPower > 5) {
          fail("time-signature meta event is outside supported bounds.");
        }
        timeSignatures.push({
          tick, numerator, denominator: 2 ** denominatorPower, trackIndex, eventOrder
        });
      } else if (metaType === 0x2f) {
        endTick = Math.max(endTick, tick);
        offset = limit;
        break;
      }
      continue;
    }

    if (status === 0xf0 || status === 0xf7) {
      const cursor = { offset };
      const size = readVlq(data, cursor, limit);
      offset = cursor.offset + size;
      if (offset > limit) fail("system-exclusive event extends beyond its track.");
      continue;
    }
    if (status >= 0xf0) fail("unsupported system status 0x" + status.toString(16) + " in track " + trackIndex + ".");

    const command = status & 0xf0;
    const channel = status & 0x0f;
    const dataLength = command === 0xc0 || command === 0xd0 ? 1 : 2;
    if (![0x80, 0x90, 0xa0, 0xb0, 0xc0, 0xd0, 0xe0].includes(command)) {
      fail("unsupported channel command 0x" + command.toString(16) + ".");
    }
    if (offset + dataLength > limit) fail("truncated channel event.");
    const first = data[offset++];
    const second = dataLength === 2 ? data[offset++] : 0;
    if (first >= 0x80 || second >= 0x80) fail("channel data bytes must be seven-bit values.");

    if (command === 0x90 || command === 0x80) {
      const isNoteOn = command === 0x90 && second > 0;
      const key = channel + ":" + first;
      channels.add(channel);
      if (isNoteOn) {
        const queue = openNotes.get(key) || [];
        queue.push({ tick, note: first, velocity: second, channel, trackIndex, eventOrder });
        openNotes.set(key, queue);
      } else {
        const queue = openNotes.get(key);
        if (queue && queue.length) {
          const onset = queue.shift();
          noteEvents.push({ ...onset, endTick: tick });
          if (queue.length === 0) openNotes.delete(key);
        }
      }
    }
  }

  endTick = Math.max(endTick, tick);
  for (const queue of openNotes.values()) {
    for (const onset of queue) {
      if (endTick > onset.tick) noteEvents.push({ ...onset, endTick });
    }
  }
  noteEvents.sort((a, b) => a.tick - b.tick || a.eventOrder - b.eventOrder);
  return { trackIndex, trackName, noteEvents, channels: [...channels].sort((a, b) => a - b), tempos, timeSignatures, endTick };
}

function parseHeaderAndTracks(input) {
  const data = asBytes(input);
  if (data.length < 14) fail("file is too short to contain a Standard MIDI File header.");
  if (String.fromCharCode(...data.subarray(0, 4)) !== "MThd") fail("missing MThd header chunk.");
  const headerLength = readU32(data, 4);
  if (headerLength < 6 || 8 + headerLength > data.length) fail("invalid MThd header length.");
  const format = readU16(data, 8);
  const trackCount = readU16(data, 10);
  const division = readU16(data, 12);
  if (format !== 0 && format !== 1) fail("only Standard MIDI File formats 0 and 1 are supported.");
  if (trackCount < 1 || trackCount > MAX_TRACKS) fail("track count is outside the supported 1..256 range.");
  if (format === 0 && trackCount !== 1) fail("format 0 files must contain exactly one track.");
  if ((division & 0x8000) !== 0) fail("SMPTE time division is not supported; export PPQ timing instead.");
  if (division < 1) fail("PPQ ticks-per-quarter-note must be positive.");

  const tracks = [];
  let offset = 8 + headerLength;
  while (tracks.length < trackCount) {
    if (offset + 8 > data.length) fail("missing or truncated MTrk chunk.");
    const id = String.fromCharCode(...data.subarray(offset, offset + 4));
    const length = readU32(data, offset + 4);
    offset += 8;
    if (id !== "MTrk") fail("expected MTrk chunk; found " + id + ".");
    if (offset + length > data.length) fail("MTrk chunk extends beyond the file.");
    tracks.push(parseTrack(data, offset, length, tracks.length));
    offset += length;
  }
  if (offset !== data.length && data.subarray(offset).some(byte => byte !== 0)) {
    fail("unexpected non-padding bytes after the declared tracks.");
  }
  return { format, ppq: division, tracks };
}

function selectTrack(tracks, options) {
  if (options.trackIndex !== undefined && options.trackName !== undefined) {
    fail("choose either trackIndex or trackName, not both.");
  }
  let selected;
  if (options.trackIndex !== undefined) {
    const index = Number(options.trackIndex);
    if (!Number.isInteger(index) || index < 0 || index >= tracks.length) fail("trackIndex must be a valid zero-based track index.");
    selected = tracks[index];
  } else if (options.trackName !== undefined) {
    const name = String(options.trackName);
    const matches = tracks.filter(track => track.trackName === name);
    if (matches.length !== 1) {
      fail(matches.length === 0 ? 'no track is named "' + name + '".' : 'track name "' + name + '" is ambiguous; choose trackIndex.');
    }
    selected = matches[0];
  } else {
    const noteTracks = tracks.filter(track => track.noteEvents.length > 0);
    if (noteTracks.length !== 1) fail("found " + noteTracks.length + " note-bearing tracks; select the violin melody with trackIndex or trackName.");
    selected = noteTracks[0];
  }
  if (selected.noteEvents.length === 0) fail("selected track contains no matched note events.");
  return selected;
}

function selectChannel(track, requestedChannel) {
  if (requestedChannel !== undefined) {
    const channel = Number(requestedChannel);
    if (!Number.isInteger(channel) || channel < 1 || channel > 16) fail("channel must be 1..16 (MIDI channel numbering).");
    const zeroBased = channel - 1;
    const notes = track.noteEvents.filter(event => event.channel === zeroBased);
    if (notes.length === 0) fail("selected track has no notes on MIDI channel " + channel + ".");
    return { channel: zeroBased, notes };
  }
  if (track.channels.length !== 1) fail("selected track contains " + track.channels.length + " note channels; select one with channel (1..16).");
  return { channel: track.channels[0], notes: track.noteEvents };
}

function buildTempoMap(tracks) {
  const events = tracks.flatMap(track => track.tempos)
    .sort((a, b) => a.tick - b.tick || a.trackIndex - b.trackIndex || a.eventOrder - b.eventOrder);
  const map = [{ tick: 0, microsecondsPerQuarter: DEFAULT_TEMPO_US }];
  for (const item of events) {
    const next = { tick: item.tick, microsecondsPerQuarter: item.microsecondsPerQuarter };
    if (map.at(-1).tick === next.tick) map[map.length - 1] = next;
    else map.push(next);
  }
  return map;
}

function createTickConverter(tempoMap, ppq) {
  const segments = [];
  let secondsAtStart = 0;
  for (let index = 0; index < tempoMap.length; index += 1) {
    const item = tempoMap[index];
    if (index > 0) {
      const previous = tempoMap[index - 1];
      secondsAtStart += (item.tick - previous.tick) * previous.microsecondsPerQuarter / ppq / 1_000_000;
    }
    segments.push({ ...item, secondsAtStart });
  }
  return tick => {
    let selected = segments[0];
    for (let index = 1; index < segments.length; index += 1) {
      if (segments[index].tick > tick) break;
      selected = segments[index];
    }
    return selected.secondsAtStart + (tick - selected.tick) * selected.microsecondsPerQuarter / ppq / 1_000_000;
  };
}

function buildTimeSignatureMap(tracks) {
  const events = tracks.flatMap(track => track.timeSignatures)
    .sort((a, b) => a.tick - b.tick || a.trackIndex - b.trackIndex || a.eventOrder - b.eventOrder);
  const map = [{ tick: 0, numerator: 4, denominator: 4 }];
  for (const item of events) {
    const next = { tick: item.tick, numerator: item.numerator, denominator: item.denominator };
    if (map.at(-1).tick === next.tick) map[map.length - 1] = next;
    else map.push(next);
  }
  return map;
}

function roundTime(value) {
  return Math.round(value * 10_000) / 10_000;
}

function createBeatGrid(maxTick, ppq, tickToSeconds, timeSignatures) {
  const beatCount = Math.floor(maxTick / ppq) + 1;
  if (beatCount > 10_000) fail("MIDI beat grid exceeds 10,000 beats.");
  const beatTimes = [];
  for (let beat = 0; beat <= beatCount; beat += 1) {
    const tick = beat * ppq;
    if (tick > maxTick) break;
    beatTimes.push(roundTime(tickToSeconds(tick)));
  }

  const downbeats = [];
  for (let index = 0; index < timeSignatures.length; index += 1) {
    const item = timeSignatures[index];
    const nextTick = timeSignatures[index + 1]?.tick ?? maxTick + 1;
    const measureTicks = ppq * item.numerator * 4 / item.denominator;
    if (!Number.isFinite(measureTicks) || measureTicks < 1) fail("time signature cannot be represented as a positive measure length.");
    for (let tick = item.tick; tick < nextTick && tick <= maxTick; tick += measureTicks) {
      downbeats.push(roundTime(tickToSeconds(tick)));
      if (downbeats.length > 2_500) fail("MIDI downbeat grid exceeds 2,500 measures.");
    }
  }
  return { beatTimes, downbeats };
}

function reducePolyphony(events, policy) {
  const sorted = [...events].sort((a, b) => a.tick - b.tick || a.eventOrder - b.eventOrder);
  const groups = [];
  for (const event of sorted) {
    const group = groups.at(-1);
    if (group && group[0].tick === event.tick) group.push(event);
    else groups.push([event]);
  }
  const output = [];
  let discarded = 0;
  for (const group of groups) {
    const pitches = new Set(group.map(event => event.note));
    if (pitches.size > 1) {
      if (policy !== "highest-velocity") {
        fail("simultaneous polyphonic notes were found; choose polyphonyPolicy='highest-velocity' only if that simplification is intended.");
      }
      const selected = [...group].sort((a, b) => b.velocity - a.velocity || b.note - a.note || a.eventOrder - b.eventOrder)[0];
      output.push(selected);
      discarded += group.length - 1;
    } else {
      output.push(group[0]);
      discarded += group.length - 1;
    }
  }
  return { events: output, discarded };
}

/**
 * Parse a Standard MIDI File and produce the review adapter's JSON event sidecar.
 * trackIndex is zero-based; channel is one-based 1..16. Chords are rejected
 * unless the caller explicitly enables the lossy highest-velocity policy.
 */
export function parseStandardMidiFile(input, options = {}) {
  const parsed = parseHeaderAndTracks(input);
  const track = selectTrack(parsed.tracks, options);
  const channel = selectChannel(track, options.channel);
  const policy = options.polyphonyPolicy ?? "reject";
  if (!["reject", "highest-velocity"].includes(policy)) fail("polyphonyPolicy must be 'reject' or 'highest-velocity'.");
  const reduced = reducePolyphony(channel.notes, policy);
  if (reduced.events.length === 0) fail("selected track/channel has no usable note events.");

  const tempoMap = buildTempoMap(parsed.tracks);
  const signatureMap = buildTimeSignatureMap(parsed.tracks);
  const tickToSeconds = createTickConverter(tempoMap, parsed.ppq);
  const lastTick = Math.max(track.endTick, ...reduced.events.map(event => event.endTick));
  // Keep at least one full quarter-note grid interval even for a very short
  // pickup clip; this adds trailing silence to the sidecar, never note length.
  const timelineEndTick = Math.max(lastTick, parsed.ppq);
  const durationSeconds = tickToSeconds(timelineEndTick);
  if (!Number.isFinite(durationSeconds) || durationSeconds <= 0 || durationSeconds > MAX_SECONDS) {
    fail("selected MIDI track duration must be greater than zero and no more than 600 seconds.");
  }
  const bpm = 60_000_000 / tempoMap[0].microsecondsPerQuarter;
  if (tempoMap.some(item => {
    const mappedBpm = 60_000_000 / item.microsecondsPerQuarter;
    return mappedBpm < 40 || mappedBpm > 240;
  })) {
    fail("every tempo segment must remain between 40 and 240 BPM for the review bow-timing model.");
  }

  const monophonic = [...reduced.events].sort((a, b) => a.tick - b.tick || a.eventOrder - b.eventOrder);
  for (let index = 0; index < monophonic.length - 1; index += 1) {
    if (monophonic[index + 1].tick < monophonic[index].endTick) {
      monophonic[index] = { ...monophonic[index], endTick: monophonic[index + 1].tick };
    }
  }
  const grid = createBeatGrid(timelineEndTick, parsed.ppq, tickToSeconds, signatureMap);
  const noteEvents = monophonic.filter(event => event.endTick > event.tick).map(event => ({
    time: roundTime(tickToSeconds(event.tick)),
    note: event.note,
    velocity: event.velocity,
    duration_seconds: roundTime(tickToSeconds(event.endTick) - tickToSeconds(event.tick)),
  }));
  if (noteEvents.length === 0) fail("no positive-duration note events remain after monophonic overlap handling.");

  const trackLabel = track.trackName || "track-" + track.trackIndex;
  return {
    schema_version: 1,
    source: "midi:" + String(options.sourceName || "input.mid").split(/[\\/]/u).at(-1),
    confidence: 1,
    bpm: roundTime(bpm),
    duration_seconds: roundTime(durationSeconds),
    beat_times: grid.beatTimes,
    downbeats: grid.downbeats,
    note_events: noteEvents,
    midi_metadata: {
      format: parsed.format,
      ppq: parsed.ppq,
      track_index: track.trackIndex,
      track_name: track.trackName,
      track_label: trackLabel,
      channel: channel.channel + 1,
      initial_time_signature: {
        numerator: signatureMap[0].numerator,
        denominator: signatureMap[0].denominator,
      },
      tempo_change_count: Math.max(0, tempoMap.length - 1),
      polyphony_policy: policy,
      discarded_simultaneous_notes: reduced.discarded,
      note_count_before_polyphony_reduction: channel.notes.length,
      note_count_after_polyphony_reduction: reduced.events.length,
      mapped_first_position_notes: noteEvents.filter(event => mapViolinFirstPositionPitch(event.note).status === "first_position").length,
      open_string_notes: noteEvents.filter(event => mapViolinFirstPositionPitch(event.note).status === "open_string").length,
      unsupported_first_position_notes: noteEvents.filter(event => mapViolinFirstPositionPitch(event.note).status === "outside_first_position").length,
    },
  };
}
