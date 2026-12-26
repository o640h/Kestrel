// Even 60 fps playback of scenes that arrive about four times a second.
//
// Drawing each scene as it lands would jump. Instead the globe is drawn a fraction of a second in
// the past, where there is always a scene on either side to blend between. This is pure picture
// blending: every scene it blends was worked out by the server.

import type { GlobeScene, Vec3 } from "./types";

const DELAY_MS = 450; // one server push, plus room for it to arrive late
const KEEP = 8;
const EASE = 0.03; // share of a clock correction taken up each frame

/** A scene ready to draw. The player reuses one of these, so nothing is allocated per frame. */
export interface Scene {
  craft: Vec3;
  sun: Vec3;
  view: Vec3;
  /** x, y, z of each point, oldest first. */
  trail: Float64Array;
}

interface Stamped extends Scene {
  at: number; // server clock, ms
}

/** Blend two points along the arc between them, so an orbit does not sag towards the Earth. */
function arc(
  a: ArrayLike<number>,
  b: ArrayLike<number>,
  f: number,
  out: Vec3 | Float64Array,
  i = 0,
) {
  const ax = a[i]!;
  const ay = a[i + 1]!;
  const az = a[i + 2]!;
  const bx = b[i]!;
  const by = b[i + 1]!;
  const bz = b[i + 2]!;
  const x = ax + (bx - ax) * f;
  const y = ay + (by - ay) * f;
  const z = az + (bz - az) * f;
  const ra = Math.sqrt(ax * ax + ay * ay + az * az);
  const rb = Math.sqrt(bx * bx + by * by + bz * bz);
  const k = (ra + (rb - ra) * f) / (Math.sqrt(x * x + y * y + z * z) || 1);
  out[i] = x * k;
  out[i + 1] = y * k;
  out[i + 2] = z * k;
}

export class ScenePlayer {
  private scenes: Stamped[] = [];
  /** Page clock minus server clock, taken from the fastest delivery seen. */
  private offset = Infinity;
  /** The same, but eased, so a correction never shows as a skip. */
  private eased = Infinity;
  private out: Scene = {
    craft: [0, 0, 0],
    sun: [0, 0, 0],
    view: [0, 0, 0],
    trail: new Float64Array(0),
  };

  push(scene: GlobeScene, now: number) {
    const at = scene.stamp_s * 1000;
    const last = this.scenes.at(-1);
    if (last && at <= last.at && last.at - at < 1000) return; // same poll, nothing new
    const sample = now - at;
    if (Math.abs(sample - this.offset) > 2000) {
      // First scene, or the server was restarted
      this.offset = this.eased = sample;
      this.scenes = [];
    }
    this.offset = Math.min(this.offset + 0.5, sample);
    const { craft, sun, view } = scene;
    this.scenes.push({ at, craft, sun, view, trail: Float64Array.from(scene.trail.flat()) });
    if (this.scenes.length > KEEP) this.scenes.shift();
  }

  clear() {
    this.scenes = [];
  }

  /** The scene for this frame. It is overwritten by the next call. */
  at(now: number): Scene | null {
    this.eased += (this.offset - this.eased) * EASE;
    const t = now - this.eased - DELAY_MS;
    const next = this.scenes.findIndex((s) => s.at > t);
    if (next < 0) return this.scenes.at(-1) ?? null;
    const b = this.scenes[next]!;
    const a = this.scenes[next - 1];
    if (!a || a.trail.length !== b.trail.length) return b;
    const f = (t - a.at) / (b.at - a.at);
    const out = this.out;
    if (out.trail.length !== b.trail.length) out.trail = new Float64Array(b.trail.length);
    arc(a.craft, b.craft, f, out.craft);
    arc(a.sun, b.sun, f, out.sun);
    arc(a.view, b.view, f, out.view);
    for (let i = 0; i < b.trail.length; i += 3) arc(a.trail, b.trail, f, out.trail, i);
    return out;
  }
}
