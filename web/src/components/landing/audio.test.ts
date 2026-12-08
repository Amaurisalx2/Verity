import { describe, expect, it } from "vitest";
import { frequencyBands, rmsLevel, smooth, smoothBands, waveformPeaks } from "./audio";

describe("rmsLevel", () => {
  it("is 0 for silence and empty input", () => {
    expect(rmsLevel(new Uint8Array(256).fill(128))).toBe(0);
    expect(rmsLevel([])).toBe(0);
  });
  it("grows with amplitude and clamps at 1", () => {
    const wave = (a: number) => Uint8Array.from({ length: 256 }, (_, i) => 128 + (i % 2 ? a : -a));
    expect(rmsLevel(wave(10))).toBeLessThan(rmsLevel(wave(30)));
    expect(rmsLevel(wave(127))).toBe(1);
  });
});

describe("frequencyBands", () => {
  const sr = 48000;
  const bins = 512; // 46.875 Hz per bin
  it("returns the requested number of bands, all 0 for silence", () => {
    expect(frequencyBands(new Uint8Array(bins), 8, sr)).toEqual(new Array(8).fill(0));
  });
  it("puts a low tone in a low band and a high tone in a high band", () => {
    const tone = (hz: number) => { const f = new Uint8Array(bins); f[Math.round(hz / (sr / 2 / bins))] = 255; return f; };
    const peak = (b: number[]) => b.indexOf(Math.max(...b));
    expect(peak(frequencyBands(tone(150), 8, sr))).toBeLessThan(2);
    expect(peak(frequencyBands(tone(5000), 8, sr))).toBeGreaterThan(5);
  });
  it("keeps values within 0..1", () => {
    const b = frequencyBands(new Uint8Array(bins).fill(255), 8, sr);
    expect(Math.max(...b)).toBeLessThanOrEqual(1);
    expect(Math.min(...b)).toBeGreaterThan(0);
  });
});

describe("smoothing", () => {
  it("attacks faster than it releases", () => {
    expect(smooth(0, 1)).toBeGreaterThan(1 - smooth(1, 0));
    expect(smooth(0.5, 0.5)).toBe(0.5);
  });
  it("converges to a steady input", () => {
    let v = 0;
    for (let i = 0; i < 60; i++) v = smooth(v, 0.8);
    expect(v).toBeCloseTo(0.8, 3);
  });
  it("smooths band arrays element-wise, treating a missing previous value as 0", () => {
    expect(smoothBands([], [1, 0])).toEqual([0.5, 0]);
  });
});

describe("waveformPeaks", () => {
  it("keeps the loudest sample of each bucket", () => {
    expect(waveformPeaks([0.1, 0.9, 0.2, 0.3, 0.8, 0.1], 3)).toEqual([0.9, 0.3, 0.8]);
  });
  it("returns short histories unchanged and nothing for a zero count", () => {
    expect(waveformPeaks([0.2, 0.4], 8)).toEqual([0.2, 0.4]);
    expect(waveformPeaks([0.2], 0)).toEqual([]);
  });
});
