import { type PointerEvent, useEffect, useRef, useState } from "react";
import { Globe, loadGlobeAssets } from "../globe";
import { ScenePlayer } from "../playback";
import type { Snapshot, Station } from "../types";

const DEG = Math.PI / 180;
const DRAG_DEG_PER_PX = 0.2;
const MAX_LAT = 85;
const GLIDE_S = 0.35; // how quickly a flick of the globe runs down
const RETURN_S = 1.8; // how long it takes to come back to the craft
const FADE_OUT_MS = 400; // matches .globe-view in styles.css
const ARRIVE_DEG = 14; // how far the Earth turns into place as it appears
const IDLE_S = 10; // left alone this long, it follows again
/** Faster than this the globe spins like a top, so the camera holds still unless asked to follow. */
const MAX_FOLLOW_WARP = 100;

const wrap = (deg: number) => ((((deg + 180) % 360) + 360) % 360) - 180;
const clampLat = (lat: number) => Math.min(MAX_LAT, Math.max(-MAX_LAT, lat));
/** Eases in and out with no jolt at either end. */
const smooth = (t: number) => t * t * t * (t * (6 * t - 15) + 10);

const calm = matchMedia("(prefers-reduced-motion: reduce)");

/** Camera state, kept outside React because it changes every frame. */
class Camera {
  dragging = false;
  private following = true;
  /** Asked to follow, however fast that turns the globe. */
  private chasing = false;
  /** Degrees per second while gliding after a flick. */
  private speed = { lat: 0, lon: 0 };
  private touched = 0;
  /** Where a return to the craft started from, relative to the craft's view. */
  private from = { lat: 0, lon: 0, t: 1 };
  private locked = false;
  private seen = false;
  private told = true;

  /** `onLock` hears whenever the camera starts or stops moving with the craft. */
  constructor(private readonly onLock: (locked: boolean) => void) {}

  grab(now: number) {
    this.dragging = true;
    this.touched = now;
    this.speed = { lat: 0, lon: 0 };
  }

  drag(globe: Globe, dx: number, dy: number, now: number) {
    const dt = Math.max(0.008, (now - this.touched) / 1000);
    this.touched = now;
    this.following = this.chasing = false;
    const lon = -dx * DRAG_DEG_PER_PX;
    const lat = dy * DRAG_DEG_PER_PX;
    this.speed.lon += (lon / dt - this.speed.lon) * 0.4;
    this.speed.lat += (lat / dt - this.speed.lat) * 0.4;
    globe.lon += lon;
    globe.lat = clampLat(globe.lat + lat);
  }

  release(now: number) {
    // Held still before letting go means no flick
    if (now - this.touched > 80) this.speed = { lat: 0, lon: 0 };
    this.dragging = false;
    this.touched = now;
  }

  follow() {
    this.following = this.chasing = true;
  }

  /** Forget the last view, so the next scene opens on the craft instead of swinging across to it. */
  reset() {
    this.seen = false;
    this.locked = false;
    this.speed = { lat: 0, lon: 0 };
    this.following = true;
    this.chasing = false;
  }

  update(globe: Globe, view: readonly number[] | undefined, warp: number, now: number, dt: number) {
    if (!this.dragging && !this.following) {
      const slow = Math.exp(-dt / GLIDE_S);
      globe.lon += this.speed.lon * dt;
      globe.lat = clampLat(globe.lat + this.speed.lat * dt);
      this.speed.lon *= slow;
      this.speed.lat *= slow;
      if (now - this.touched > IDLE_S * 1000) this.following = true;
    }
    if (warp <= MAX_FOLLOW_WARP) this.chasing = false;
    const locked = this.following && !!view && (this.chasing || warp <= MAX_FOLLOW_WARP);
    if (view && (locked || !this.seen)) {
      const lat = Math.asin(Math.max(-1, Math.min(1, view[2]!))) / DEG;
      const lon = Math.atan2(view[1]!, view[0]!) / DEG;
      if (!this.seen) {
        this.seen = true;
        this.from = { lat: 0, lon: calm.matches ? 0 : -ARRIVE_DEG, t: 0 };
      } else if (!this.locked)
        this.from = { lat: globe.lat - lat, lon: wrap(globe.lon - lon), t: 0 };
      this.from.t = Math.min(1, this.from.t + dt / RETURN_S);
      const left = 1 - smooth(this.from.t);
      globe.lat = lat + this.from.lat * left;
      globe.lon = lon + this.from.lon * left;
    }
    globe.lon = wrap(globe.lon);
    this.locked = locked;
    if (locked !== this.told) this.onLock((this.told = locked));
  }
}

export function GlobeView({ snapshot }: { snapshot: Snapshot | null }) {
  const surface = useRef<HTMLCanvasElement>(null);
  const overlay = useRef<HTMLCanvasElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const globe = useRef<Globe | null>(null);
  const pointer = useRef({ x: 0, y: 0 });
  const live = useRef<{ stations: Station[]; warp: number }>({ stations: [], warp: 1 });
  const [player] = useState(() => new ScenePlayer());
  const [following, setFollowing] = useState(true);
  const [camera] = useState(() => new Camera(setFollowing));
  /** The Earth shows only once there is a real scene to draw; until then a skeleton holds its place. */
  const [shown, setShown] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Hand each new scene to the player; the frame loop below does all the drawing
  useEffect(() => {
    if (!snapshot) return;
    live.current = { stations: snapshot.stations, warp: snapshot.status.warp };
    if (snapshot.globe) player.push(snapshot.globe, performance.now());
    else player.clear();
  }, [snapshot, player]);

  useEffect(() => {
    let cancelled = false;
    let frame = 0;
    let before = performance.now();
    let size = { w: 0, h: 0 };
    let showing = false;
    let hiddenAt = -Infinity;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) size = { w: entry.contentRect.width, h: entry.contentRect.height };
    });
    observer.observe(stage.current!);

    const draw = (now: number) => {
      frame = requestAnimationFrame(draw);
      const g = globe.current;
      if (!g || !size.w || !size.h) return;
      const dt = Math.min(0.1, Math.max(0, now - before) / 1000);
      before = now;
      const scene = player.at(now);
      if (!scene) {
        // A new session is starting: fade out over the last picture
        if (showing) {
          showing = false;
          hiddenAt = now;
          setShown(false);
        }
        return;
      }
      if (!showing) {
        if (now - hiddenAt < FADE_OUT_MS) return; // still fading, so do not swap the picture yet
        showing = true;
        camera.reset();
        setShown(true);
      }
      const { warp, stations } = live.current;
      camera.update(g, scene.view, warp, now, dt);
      g.draw(size.w, size.h, now, scene, stations);
    };

    Promise.all([loadGlobeAssets(), document.fonts.load("500 11px 'JetBrains Mono'")])
      .then(([[image, lights]]) => {
        if (!cancelled) {
          globe.current = new Globe(surface.current!, overlay.current!, image, lights);
          frame = requestAnimationFrame(draw);
        }
        image.close();
      })
      .catch((e: unknown) => {
        console.error(e);
        if (!cancelled) setError("Globe Unavailable");
      });
    return () => {
      cancelled = true;
      cancelAnimationFrame(frame);
      observer.disconnect();
      globe.current?.dispose();
      globe.current = null;
    };
  }, [camera, player]);

  const down = (e: PointerEvent<HTMLDivElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    pointer.current = { x: e.clientX, y: e.clientY };
    camera.grab(performance.now());
  };
  const move = (e: PointerEvent) => {
    const dx = e.clientX - pointer.current.x;
    const dy = e.clientY - pointer.current.y;
    if (!camera.dragging || !globe.current || (!dx && !dy)) return;
    pointer.current = { x: e.clientX, y: e.clientY };
    camera.drag(globe.current, dx, dy, performance.now());
  };
  const up = () => camera.dragging && camera.release(performance.now());

  return (
    <section className="panel base globe" aria-label="Globe">
      <div
        className={shown ? "globe-stage shown" : "globe-stage"}
        ref={stage}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={up}
      >
        {!error && <div className="globe-skeleton" aria-hidden="true" />}
        <div className="globe-view">
          <canvas ref={surface} aria-hidden="true" />
          <canvas ref={overlay} role="img" aria-label="Orbit, spacecraft and ground stations" />
        </div>
      </div>
      {error && <span className="empty">{error}</span>}
      <button
        type="button"
        className={following ? "button follow hidden" : "button follow"}
        tabIndex={following ? -1 : 0}
        aria-hidden={following}
        onClick={() => camera.follow()}
      >
        Follow
      </button>
    </section>
  );
}
