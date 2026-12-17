/** Shared standard-tuning, first-position violin pitch mapping. */
export function mapViolinFirstPositionPitch(note) {
  const midi = Number(note);
  if (!Number.isInteger(midi) || midi < 0 || midi > 127) {
    return { status: "invalid_note", note: midi, string: null, finger: null, finger_number: null };
  }
  const strings = [
    { name: "G", open_note: 55 },
    { name: "D", open_note: 62 },
    { name: "A", open_note: 69 },
    { name: "E", open_note: 76 }
  ];
  const open = strings.find(item => item.open_note === midi);
  if (open) {
    return {
      status: "open_string", note: midi, string: open.name,
      open_string_note: open.open_note, semitones_above_open: 0,
      finger: null, finger_number: 0, position: 1
    };
  }
  const selected = strings.find(item => midi > item.open_note && midi - item.open_note <= 7);
  if (!selected) {
    return {
      status: "outside_first_position", note: midi, string: null,
      open_string_note: null, semitones_above_open: null,
      finger: null, finger_number: null, position: null
    };
  }
  const offset = midi - selected.open_note;
  const fingerNumber = offset <= 2 ? 1 : offset <= 4 ? 2 : offset <= 6 ? 3 : 4;
  const finger = ["finger_index", "finger_middle", "finger_ring", "finger_little"][fingerNumber - 1];
  return {
    status: "first_position", note: midi, string: selected.name,
    open_string_note: selected.open_note, semitones_above_open: offset,
    finger, finger_number: fingerNumber, position: 1
  };
}


/** Validate and normalize the measured beat/pitch sidecar used by the 3D review adapter. */
export function normalizeViolinPerformanceTimeline(input, { duration = 30 } = {}) {
  const total = Number(duration);
  const maxDuration = Number.isFinite(total) && total > 0 ? Math.min(600, total) : 30;
  const source = input && typeof input === "object" ? input : {};
  const bpm = Number(source.bpm);
  const confidence = Number(source.confidence ?? 0);
  const timingValid = Number.isFinite(bpm) && bpm >= 40 && bpm <= 240 &&
    Number.isFinite(confidence) && confidence >= 0.28;
  const cleanTimes = values => [...new Set((Array.isArray(values) ? values : [])
    .map(Number)
    .filter(value => Number.isFinite(value) && value >= 0 && value <= maxDuration)
    .map(value => Math.round(value * 10000) / 10000))]
    .sort((a, b) => a - b);
  const beatTimes = cleanTimes(source.beat_times);
  const downbeats = cleanTimes(source.downbeats);
  const events = (Array.isArray(source.note_events) ? source.note_events : [])
    .map(event => {
      const time = Number(event?.time);
      const note = Number(event?.note);
      const velocity = Number(event?.velocity ?? 76);
      const durationSeconds = Number(event?.duration_seconds ?? event?.durationSeconds ?? 0.2);
      if (!Number.isFinite(time) || time < 0 || time > maxDuration ||
          !Number.isInteger(note) || note < 0 || note > 127 ||
          !Number.isFinite(velocity) || velocity < 1 || velocity > 127 ||
          !Number.isFinite(durationSeconds) || durationSeconds <= 0) return null;
      return {
        time: Math.round(time * 10000) / 10000,
        note,
        velocity,
        duration_seconds: Math.min(8, durationSeconds),
        ...mapViolinFirstPositionPitch(note)
      };
    })
    .filter(Boolean)
    .sort((a, b) => a.time - b.time);
  // This preview is monophonic. A new onset ends the previous note, preventing
  // an older long note from becoming active again after a later short note ends.
  const monophonicEvents = [];
  for (const event of events) {
    const previous = monophonicEvents.at(-1);
    if (previous && event.time <= previous.time) {
      monophonicEvents.pop();
    } else if (previous) {
      previous.duration_seconds = Math.min(
        previous.duration_seconds,
        event.time - previous.time
      );
    }
    monophonicEvents.push(event);
  }
  const hasBeatGrid = timingValid && beatTimes.length >= 2;
  return Object.freeze({
    schema_version: 1,
    source: String(source.source || source.analysis_source || "review_event_timeline"),
    bpm: timingValid ? bpm : null,
    confidence: Number.isFinite(confidence) ? Math.max(0, Math.min(1, confidence)) : 0,
    timing_status: hasBeatGrid ? "beat_synchronized" : "fallback_timing",
    duration_seconds: maxDuration,
    beat_times: beatTimes,
    downbeats,
    note_events: monophonicEvents,
    summary: {
      mapped_note_count: monophonicEvents.filter(event => event.status === "first_position").length,
      open_string_note_count: monophonicEvents.filter(event => event.status === "open_string").length,
      unsupported_note_count: monophonicEvents.filter(event => event.status !== "first_position" && event.status !== "open_string").length,
      invalid_event_count: Array.isArray(source.note_events) ? source.note_events.length - events.length : 0
    }
  });
}

/** Return the single active monophonic violin note, or null during rests. */
export function sampleViolinFingering(timeSeconds, timeline) {
  const time = Number(timeSeconds);
  if (!Number.isFinite(time) || time < 0) {
    throw new TypeError("Violin fingering seek time must be finite and non-negative.");
  }
  const events = Array.isArray(timeline?.note_events) ? timeline.note_events : [];
  let selected = null;
  for (const event of events) {
    if (event.time > time) break;
    if (time < event.time + event.duration_seconds) selected = event;
  }
  if (!selected) return null;
  const elapsed = time - selected.time;
  const remaining = selected.time + selected.duration_seconds - time;
  const attack = Math.min(1, Math.max(0, elapsed / 0.035));
  const release = Math.min(1, Math.max(0, remaining / 0.055));
  return {
    ...selected,
    pressure: Math.min(1, selected.velocity / 100) * attack * release,
    active: true
  };
}

/** Beat-grid bow position and stroke direction at an absolute seek time. */
export function sampleBeatSynchronizedBow(timeSeconds, timeline, { amplitude = 0.12, fallbackHz = 0.75, phase = 0 } = {}) {
  const time = Number(timeSeconds);
  const phaseOffset = Number(phase);
  if (!Number.isFinite(time) || time < 0 || !Number.isFinite(phaseOffset)) {
    throw new TypeError("Bow synchronization requires a finite non-negative time and finite phase.");
  }
  const beats = Array.isArray(timeline?.beat_times) ? timeline.beat_times : [];
  const useBeatGrid = timeline?.timing_status === "beat_synchronized" && beats.length >= 2;
  if (!useBeatGrid) {
    const angle = 2 * Math.PI * Math.max(0.05, Number(fallbackHz) || 0.75) * time + phaseOffset;
    const velocity = Math.cos(angle);
    return {
      offset: Number(amplitude) * Math.sin(angle),
      direction: velocity >= 0 ? 1 : -1,
      phase: angle,
      source: "fallback_oscillator",
      beat_index: null
    };
  }
  let index = 0;
  let progress = 0;
  if (time < beats[0]) {
    const period = 60 / timeline.bpm;
    progress = (time - beats[0]) / period;
  } else {
    while (index + 1 < beats.length && beats[index + 1] <= time) index += 1;
    const start = beats[index];
    const end = beats[index + 1] ?? (start + 60 / timeline.bpm);
    progress = (time - start) / Math.max(0.08, end - start);
  }
  const angle = Math.PI * (index + progress) + phaseOffset;
  const downbeat = Array.isArray(timeline.downbeats) && timeline.downbeats.some(value => Math.abs(value - time) <= 0.12);
  const gain = downbeat ? 1.08 : 1;
  const velocity = -Math.sin(angle);
  return {
    offset: Number(amplitude) * gain * Math.cos(angle),
    direction: velocity >= 0 ? 1 : -1,
    phase: angle,
    source: "measured_beat_grid",
    beat_index: index
  };
}
