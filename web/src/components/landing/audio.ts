/** Pure audio-analysis helpers behind the microphone control: amplitude, frequency bands, smoothing, waveform peaks. */

const clamp01 = (x: number) => (x < 0 ? 0 : x > 1 ? 1 : x);

/** Root-mean-square amplitude 0..1 of an `AnalyserNode.getByteTimeDomainData` buffer (128 is silence), lightly boosted so speech reads. */
export function rmsLevel(timeDomain: ArrayLike<number>, gain = 3): number {
  const n = timeDomain.length;
  if (!n) return 0;
  let sum = 0;
  for (let i = 0; i < n; i++) {
    const v = (timeDomain[i] - 128) / 128;
    sum += v * v;
  }
  return clamp01(Math.sqrt(sum / n) * gain);
}

/**
 * `count` frequency bands 0..1 (low to high) from an `AnalyserNode.getByteFrequencyData` buffer, on geometrically spaced
 * edges between `minHz` and `maxHz` so the low bands are not starved.
 */
export function frequencyBands(freq: ArrayLike<number>, count = 8, sampleRate = 48000, minHz = 80, maxHz = 8000): number[] {
  const bins = freq.length;
  const out = new Array<number>(count).fill(0);
  if (!bins || count <= 0) return out;
  const hzPerBin = sampleRate / 2 / bins;
  const top = Math.min(maxHz, sampleRate / 2);
  const ratio = Math.pow(top / minHz, 1 / count);
  for (let b = 0; b < count; b++) {
    const lo = minHz * Math.pow(ratio, b);
    const hi = lo * ratio;
    let from = Math.floor(lo / hzPerBin);
    let to = Math.ceil(hi / hzPerBin);
    from = Math.min(Math.max(from, 0), bins - 1);
    to = Math.min(Math.max(to, from + 1), bins);
    let sum = 0;
    for (let i = from; i < to; i++) sum += freq[i];
    out[b] = clamp01(sum / (to - from) / 255);
  }
  return out;
}

/** Exponential smoothing with a fast attack and a slower release, so the sphere reacts quickly and settles gently. */
export function smooth(prev: number, next: number, attack = 0.5, release = 0.12): number {
  const k = next > prev ? attack : release;
  return prev + (next - prev) * k;
}

export function smoothBands(prev: number[], next: number[], attack = 0.5, release = 0.12): number[] {
  return next.map((v, i) => smooth(prev[i] ?? 0, v, attack, release));
}

/** Reduce a level history to at most `count` bars, keeping the loudest sample of each bucket. */
export function waveformPeaks(levels: number[], count: number): number[] {
  if (count <= 0) return [];
  if (levels.length <= count) return levels.slice();
  const out: number[] = [];
  for (let b = 0; b < count; b++) {
    const from = Math.floor((b * levels.length) / count);
    const to = Math.max(from + 1, Math.floor(((b + 1) * levels.length) / count));
    let peak = 0;
    for (let i = from; i < to; i++) if (levels[i] > peak) peak = levels[i];
    out.push(peak);
  }
  return out;
}
