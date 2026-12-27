// The globe: a WebGL Earth, with a 2D canvas on top for the orbit, craft and ground stations.
// Works in Earth-fixed coordinates, in Earth radii. It only draws the scene the server sends.

import type { Scene } from "./playback";
import type { Station, Vec3 } from "./types";

const DEG = Math.PI / 180;
const CAMERA_R = 5.1;
/** Screen radius of the Earth's edge, in the shader's units. */
const EDGE = Math.tan(Math.asin(1 / CAMERA_R));
const RIPPLE_S = 3.2;
const RIPPLE_DEG = 6.5;
/** Movement too small to see, in CSS pixels. Skipping it saves most of the work at 1x. */
const STILL_PX = 0.04;

type Point = [x: number, y: number, visible: boolean];

const onSphere = (lat: number, lon: number): Vec3 => [
  Math.cos(lat * DEG) * Math.cos(lon * DEG),
  Math.cos(lat * DEG) * Math.sin(lon * DEG),
  Math.sin(lat * DEG),
];

const QUAD_VS = `#version 300 es
in vec2 a;void main(){gl_Position=vec4(a,0,1);}`;

// Four rays per pixel against a unit sphere, then a thin atmosphere ring outside it.
const EARTH_FS = `#version 300 es
precision highp float;
uniform vec2 c;uniform float k;uniform vec3 E,N,F,sun;uniform sampler2D t;
uniform vec3 sea,land,mountains,valleys,coast,air;
out vec4 color;
const float PI=3.14159265;
const float RIM=1.004;
vec2 gx,gy;
vec3 dir(vec2 q){vec2 p=(q-c)*k;return normalize(-F+p.x*E+p.y*N);}
vec2 uv(vec3 n){return vec2(atan(n.y,n.x)/(2.*PI)+.5,.5-asin(clamp(n.z,-1.,1.))/PI);}
vec3 surf(vec3 n){
  vec3 s=textureGrad(t,uv(n),gx,gy).rgb;
  float l=smoothstep(.4,.6,s.r);
  vec3 col=land;
  float v=s.g-.7843;
  float m=smoothstep(.004,.085,abs(v))*l;
  col=mix(col,v>0.?mountains:valleys,(v>0.?.15:.45)*m);
  col*=mix(.88,1.1,smoothstep(-.45,.55,dot(n,sun)));
  col=mix(sea,col,l);
  float e=1.-abs(s.r*2.-1.);
  return mix(col,coast,.24*smoothstep(.1,.9,e));
}
vec4 ray(vec2 q){
  vec3 o=F*${CAMERA_R};
  vec3 d=dir(q);
  float b=dot(o,d);
  float cc=dot(o,o);
  float h=b*b-cc+1.;
  if(h>0.)return vec4(surf(normalize(o+d*(-b-sqrt(h)))),1.);
  if(b*b-cc+RIM*RIM>0.){
    vec3 n=normalize(o-d*b);
    float a=.46*mix(.10,1.,smoothstep(-.3,.25,dot(n,sun)));
    return vec4(air*a,a);
  }
  return vec4(0.);
}
void main(){
  vec2 q=gl_FragCoord.xy;
  // How far the map moves across one pixel picks its level of detail, so terrain does not shimmer.
  // Longitude jumps at the date line, so take it from whichever branch is continuous.
  vec3 o=F*${CAMERA_R};
  vec3 d=dir(q);
  float b=dot(o,d);
  vec2 u=uv(normalize(o+d*(-b-sqrt(max(0.,b*b-dot(o,o)+1.)))));
  float w=fract(u.x+.5);
  vec2 g1=vec2(dFdx(u.x),dFdy(u.x)),g2=vec2(dFdx(w),dFdy(w));
  vec2 g=dot(g1,g1)<dot(g2,g2)?g1:g2;
  gx=vec2(g.x,dFdx(u.y))*.5;  // each ray covers half a pixel
  gy=vec2(g.y,dFdy(u.y))*.5;
  color=(ray(q+vec2(-.25,-.25))+ray(q+vec2(.25,-.25))+ray(q+vec2(-.25,.25))+ray(q+vec2(.25,.25)))*.25;
}`;

const LIGHT_VS = `#version 300 es
in vec4 a;
uniform vec2 c,sz;uniform float k,ps;uniform vec3 E,N,F,sun;out float o;
void main(){
  float f=dot(a.xyz,F);
  vec2 q=c+vec2(dot(a.xyz,E),dot(a.xyz,N))/(${CAMERA_R}-f)/k;
  float vis=step(1./${CAMERA_R}+.004,f);
  // Lights crowd together towards the edge, so they dim there to keep their detail
  float edge=mix(.3,1.,smoothstep(.2,.75,f));
  o=vis*(1.-smoothstep(-.1,.08,dot(a.xyz,sun)))*a.w*edge;
  gl_PointSize=ps;
  gl_Position=o<.01?vec4(2,2,0,1):vec4(q/sz*2.-1.,0,1);
}`;
const LIGHT_FS = `#version 300 es
precision mediump float;in float o;uniform vec3 lights;out vec4 color;
void main(){float a=o*.5;color=vec4(lights*a,a);}`;

/** Unpacks lights.bin: longitude, latitude and brightness for each light, as 16-bit fractions. */
function lightPoints(packed: Uint16Array): Float32Array<ArrayBuffer> {
  const out = new Float32Array((packed.length / 3) * 4);
  for (let i = 0, o = 0; i < packed.length; i += 3, o += 4) {
    const lon = (packed[i]! / 65535) * 360 - 180;
    const lat = (packed[i + 1]! / 65535) * 180 - 90;
    out.set(onSphere(lat, lon), o);
    out[o + 3] = packed[i + 2]! / 65535;
  }
  return out;
}

interface Program {
  program: WebGLProgram;
  buffer: WebGLBuffer;
  /** Components per vertex. */
  size: number;
  attribute: number;
  uniforms: Record<string, WebGLUniformLocation | null>;
}

/** Colours set by the --globe-* variables in styles.css. */
const SURFACE = ["sea", "land", "mountains", "valleys", "coast", "air", "lights"] as const;
const LINES = ["grid", "orbit", "contact"] as const;

const UNIFORMS = ["c", "sz", "k", "ps", "E", "N", "F", "sun", ...SURFACE];
const calm = matchMedia("(prefers-reduced-motion: reduce)");

/** Least distance between the lines of two names, in pixels. */
const LABEL_GAP = 16;

export class Globe {
  lat = 20;
  lon = 0;
  private readonly gl: WebGL2RenderingContext;
  private readonly ctx: CanvasRenderingContext2D;
  private readonly texture: WebGLTexture;
  private readonly nudges = new Map<string, { by: number; down: boolean; at: number }>();
  private readonly earth: Program;
  private readonly lights: Program;
  private readonly lightCount: number;
  private surfaceColours: Record<string, Vec3> = {};
  private lineColours = { grid: "", orbit: "", contact: "" };
  /** The variables as last read, to tell whether any has been edited. */
  private palette = "";
  /** What was last drawn, to tell whether anything has visibly moved. */
  private drawn = { lat: NaN, lon: NaN, sun: [0, 0, 0] as Vec3, craft: [0, 0, 0] as Vec3, key: "" };

  constructor(
    private readonly surface: HTMLCanvasElement,
    private readonly overlay: HTMLCanvasElement,
    image: ImageBitmap,
    lights: Uint16Array,
  ) {
    const gl = surface.getContext("webgl2", { alpha: true, antialias: false, depth: false });
    const ctx = overlay.getContext("2d");
    if (!gl || !ctx) throw new Error("WebGL is not available");
    this.gl = gl;
    this.ctx = ctx;

    this.texture = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, this.texture);
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RG8, gl.RG, gl.UNSIGNED_BYTE, image);
    // Mipmaps and anisotropy keep distant terrain from crawling as the globe turns
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    const aniso = gl.getExtension("EXT_texture_filter_anisotropic");
    if (aniso) gl.texParameterf(gl.TEXTURE_2D, aniso.TEXTURE_MAX_ANISOTROPY_EXT, 8);

    const points = lightPoints(lights);
    this.earth = this.program(QUAD_VS, EARTH_FS, new Float32Array([-1, -1, 3, -1, -1, 3]), 2);
    this.lights = this.program(LIGHT_VS, LIGHT_FS, points, 4);
    this.lightCount = points.length / 4;
    this.readColours();
  }

  /** Takes the colours from styles.css, and says whether they have changed. */
  private readColours(): boolean {
    const style = getComputedStyle(this.surface);
    const read = (name: string) => style.getPropertyValue(`--globe-${name}`).trim();
    const palette = [...SURFACE, ...LINES].map(read).join(";");
    if (palette === this.palette) return false;
    this.palette = palette;
    // Painting a pixel turns any CSS colour into plain red, green and blue
    const g = new OffscreenCanvas(1, 1).getContext("2d", { willReadFrequently: true })!;
    for (const name of SURFACE) {
      g.fillStyle = read(name);
      g.fillRect(0, 0, 1, 1);
      const [r, gr, b] = g.getImageData(0, 0, 1, 1).data;
      this.surfaceColours[name] = [r! / 255, gr! / 255, b! / 255];
    }
    this.lineColours = { grid: read("grid"), orbit: read("orbit"), contact: read("contact") };
    return true;
  }

  private program(
    vertex: string,
    fragment: string,
    data: Float32Array<ArrayBuffer>,
    size: number,
  ): Program {
    const gl = this.gl;
    const program = gl.createProgram();
    for (const [source, type] of [
      [vertex, gl.VERTEX_SHADER],
      [fragment, gl.FRAGMENT_SHADER],
    ] as const) {
      const shader = gl.createShader(type)!;
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS))
        throw new Error(gl.getShaderInfoLog(shader) ?? "shader failed to compile");
      gl.attachShader(program, shader);
      gl.deleteShader(shader); // freed along with the program
    }
    gl.linkProgram(program);
    const buffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    const uniforms = Object.fromEntries(
      UNIFORMS.map((name) => [name, gl.getUniformLocation(program, name)]),
    );
    return { program, buffer, size, attribute: gl.getAttribLocation(program, "a"), uniforms };
  }

  /** Draw into a panel of w x h CSS pixels, doing nothing if nothing has visibly moved. */
  draw(w: number, h: number, now: number, scene: Scene, stations: Station[]) {
    // Sharp displays are drawn pixel for pixel, others at twice their resolution
    const dpr = devicePixelRatio >= 1.5 ? devicePixelRatio : devicePixelRatio * 2;
    // Fills most of the panel with room for the orbit, growing more slowly on a big display.
    // .globe-skeleton in styles.css repeats this sum, so that both circles are the same size
    const radius = Math.min(0.385 * w, 0.1 * w + 296, 0.42 * h);
    const scale = EDGE / radius;
    const sun = scene.sun;

    const last = this.drawn;
    const contact = stations.find((s) => s.in_contact);
    const key = `${w} ${h} ${dpr} ${contact?.name} ${stations.length}`;
    const resized = key !== last.key;
    const turned =
      Math.hypot(this.lat - last.lat, this.lon - last.lon) * DEG * radius > STILL_PX ||
      Math.hypot(sun[0] - last.sun[0], sun[1] - last.sun[1], sun[2] - last.sun[2]) > 1e-3;
    const craft = scene.craft;
    const flown =
      Math.hypot(craft[0] - last.craft[0], craft[1] - last.craft[1], craft[2] - last.craft[2]) *
        radius >
      STILL_PX;
    // While developing, edits to styles.css show at once
    const recoloured = import.meta.env.DEV && this.readColours();
    const surfaceDue = recoloured || resized || turned || Number.isNaN(last.lat);
    const rippling = !!contact && !calm.matches;
    if (!surfaceDue && !flown && !rippling) return;
    last.key = key;

    // Camera basis: F towards the viewer, E right, N up
    const F = onSphere(this.lat, this.lon);
    const E: Vec3 = [-Math.sin(this.lon * DEG), Math.cos(this.lon * DEG), 0];
    const N: Vec3 = [
      F[1] * E[2] - F[2] * E[1],
      F[2] * E[0] - F[0] * E[2],
      F[0] * E[1] - F[1] * E[0],
    ];
    if (surfaceDue) {
      const side = 2 * radius * 1.08; // the Earth and its air, no more
      const [pw, ph] = fit(this.surface, w, h, side, side, dpr);
      this.drawSurface(pw, ph, dpr, scale, F, E, N, sun);
      last.lat = this.lat;
      last.lon = this.lon;
      last.sun = [...sun];
    }
    last.craft = [...craft];

    const g = this.ctx;
    // Room for the orbit, and for names beyond the edge
    const reach = 2 * radius * 1.16;
    const [ow, oh] = fit(this.overlay, w, h, reach + 220, reach + 40, dpr);
    const cx = ow / dpr / 2;
    const cy = oh / dpr / 2;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, cx * 2, cy * 2);

    /** Screen position, and whether the point is in front of the Earth. */
    const project = (px: number, py: number, pz: number): Point => {
      const z = CAMERA_R - (px * F[0] + py * F[1] + pz * F[2]);
      const x = (px * E[0] + py * E[1] + pz * E[2]) / z;
      const y = (px * N[0] + py * N[1] + pz * N[2]) / z;
      const len = Math.hypot(1, x, y);
      const b = CAMERA_R / len;
      const h2 = b * b - CAMERA_R * CAMERA_R + 1;
      const hidden = h2 > 0 && z * len > b - Math.sqrt(h2) + 0.006;
      return [cx + x / scale, cy - y / scale, !hidden];
    };

    this.drawGraticule(project);
    this.drawTrail(scene.trail, project);

    g.font = "500 11px 'JetBrains Mono', monospace";
    g.textBaseline = "middle";
    const at = project(...scene.craft);
    for (const s of stations) {
      const ground = onSphere(s.lat_deg, s.lon_deg);
      if (s.in_contact && rippling) this.drawRipple(ground, now, project);
      const q = project(ground[0] * 1.001, ground[1] * 1.001, ground[2] * 1.001);
      if (!q[2]) continue;
      if (s.in_contact && at[2]) {
        g.globalAlpha = 0.7;
        g.strokeStyle = this.lineColours.contact;
        g.lineWidth = 0.8;
        g.beginPath();
        g.moveTo(q[0], q[1]);
        g.lineTo(at[0], at[1]);
        g.stroke();
        g.globalAlpha = 1;
      }
      g.fillStyle = s.in_contact ? this.lineColours.contact : "#858585";
      disc(g, q, 2);
      // Always on the same side, as a name that changes sides looks like a station that moved
      const x = q[0] + 9;
      const nudge = this.clearOf(at, s.name, x, q[1], now);
      this.label(s.name, x, q[1] + nudge, s.in_contact ? this.lineColours.contact : "#9a9a9a");
    }
    if (at[2]) {
      g.fillStyle = "rgba(237,237,237,.14)";
      disc(g, at, 8);
      g.fillStyle = "#ededed";
      disc(g, at, 2.8);
      this.label("Kestrel", at[0] + 13, at[1], "#ededed");
    }
  }

  private drawSurface(
    pw: number,
    ph: number,
    dpr: number,
    scale: number,
    F: Vec3,
    E: Vec3,
    N: Vec3,
    sun: Vec3,
  ) {
    const gl = this.gl;
    gl.viewport(0, 0, pw, ph);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    const use = ({ program, buffer, size, attribute, uniforms: u }: Program) => {
      gl.useProgram(program);
      gl.uniform2f(u.c!, pw / 2, ph / 2);
      gl.uniform2f(u.sz!, pw, ph);
      gl.uniform1f(u.k!, scale / dpr);
      gl.uniform1f(u.ps!, Math.max(1, Math.round(dpr)));
      gl.uniform3f(u.E!, ...E);
      gl.uniform3f(u.N!, ...N);
      gl.uniform3f(u.F!, ...F);
      gl.uniform3f(u.sun!, ...sun);
      for (const name of SURFACE) gl.uniform3f(u[name] ?? null, ...this.surfaceColours[name]!);
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      gl.enableVertexAttribArray(attribute);
      gl.vertexAttribPointer(attribute, size, gl.FLOAT, false, 0, 0);
    };
    use(this.earth);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    use(this.lights);
    gl.drawArrays(gl.POINTS, 0, this.lightCount);
  }

  private drawGraticule(project: (x: number, y: number, z: number) => Point) {
    const g = this.ctx;
    const curve = (at: (i: number) => Vec3, strong: boolean) => {
      g.globalAlpha = strong ? 0.07 : 0.035;
      g.beginPath();
      let pen = false;
      for (let i = 0; i <= 120; i++) {
        const q = project(...at(i));
        if (q[2] && pen) g.lineTo(q[0], q[1]);
        else if (q[2]) g.moveTo(q[0], q[1]);
        pen = q[2];
      }
      g.stroke();
    };
    g.strokeStyle = this.lineColours.grid;
    g.lineWidth = 0.6;
    for (let lat = -60; lat < 90; lat += 30) curve((i) => onSphere(lat, i * 3 - 180), !lat);
    for (let lon = -180; lon < 180; lon += 30) curve((i) => onSphere(i * 1.5 - 90, lon), !lon);
    g.globalAlpha = 1;
  }

  /** The orbit just flown, fading towards its far end. */
  private drawTrail(trail: Float64Array, project: (x: number, y: number, z: number) => Point) {
    const g = this.ctx;
    const n = trail.length / 3;
    const RUN = 4; // points that share one opacity
    g.strokeStyle = this.lineColours.orbit;
    g.lineWidth = 1.4;
    g.lineJoin = "round";
    for (let i = 0; i < n - 1; i += RUN) {
      const end = Math.min(n - 1, i + RUN);
      g.globalAlpha = 0.1 + 0.43 * (end / (n - 1)) ** 1.6;
      g.beginPath();
      let pen = false;
      for (let j = i; j <= end; j++) {
        const q = project(trail[j * 3]!, trail[j * 3 + 1]!, trail[j * 3 + 2]!);
        if (q[2] && pen) g.lineTo(q[0], q[1]);
        else if (q[2]) g.moveTo(q[0], q[1]);
        pen = q[2];
      }
      g.stroke();
    }
    g.globalAlpha = 1;
  }

  /** Two slow rings spreading over the ground from a station in contact. */
  private drawRipple(
    centre: Vec3,
    now: number,
    project: (x: number, y: number, z: number) => Point,
  ) {
    const g = this.ctx;
    // Any two directions at right angles to the centre and to each other
    const flat = Math.hypot(centre[0], centre[1]) || 1;
    const a: Vec3 = [-centre[1] / flat, centre[0] / flat, 0];
    const b: Vec3 = [-centre[2] * a[1], centre[2] * a[0], centre[0] * a[1] - centre[1] * a[0]];
    g.strokeStyle = this.lineColours.contact;
    g.lineWidth = 1;
    for (const phase of [0, 0.5]) {
      const t = (now / 1000 / RIPPLE_S + phase) % 1;
      const angle = RIPPLE_DEG * DEG * (1 - (1 - t) ** 2);
      const rise = Math.cos(angle) * 1.001;
      const reach = Math.sin(angle) * 1.001;
      g.globalAlpha = 0.5 * Math.min(1, t * 8) * (1 - t) ** 1.6;
      g.beginPath();
      let pen = false;
      for (let i = 0; i <= 48; i++) {
        const c = reach * Math.cos((i / 24) * Math.PI);
        const s = reach * Math.sin((i / 24) * Math.PI);
        const q = project(
          centre[0] * rise + a[0] * c + b[0] * s,
          centre[1] * rise + a[1] * c + b[1] * s,
          centre[2] * rise + a[2] * c + b[2] * s,
        );
        if (q[2] && pen) g.lineTo(q[0], q[1]);
        else if (q[2]) g.moveTo(q[0], q[1]);
        pen = q[2];
      }
      g.stroke();
    }
    g.globalAlpha = 1;
  }

  /** How far to slide a station's name up or down so the craft and its own name do not cover it. */
  private clearOf(craft: Point, name: string, x: number, y: number, now: number): number {
    const g = this.ctx;
    const last = this.nudges.get(name) ?? { by: 0, down: true, at: now };
    const covered =
      craft[2] &&
      Math.abs(y - craft[1]) < LABEL_GAP &&
      x < craft[0] + 13 + g.measureText("Kestrel").width + 6 &&
      x + g.measureText(name).width > craft[0] - 14;
    // Keep to one side until clear, or it would jump across as the craft flies past
    const down = last.by === 0 ? y >= craft[1] : last.down;
    const goal = covered ? craft[1] + (down ? LABEL_GAP : -LABEL_GAP) - y : 0;
    let by = last.by + (goal - last.by) * (1 - Math.exp(-(now - last.at) / 120));
    if (Math.abs(by) < 0.05) by = 0;
    this.nudges.set(name, { by, down, at: now });
    return by;
  }

  private label(text: string, x: number, y: number, colour: string) {
    const g = this.ctx;
    g.fillStyle = colour;
    g.fillText(text, x, y);
  }

  /** Browsers free GPU memory late or never when a canvas just goes away, so hand it all back. */
  dispose() {
    const gl = this.gl;
    gl.deleteTexture(this.texture);
    for (const { program, buffer } of [this.earth, this.lights]) {
      gl.deleteBuffer(buffer);
      gl.deleteProgram(program);
    }
    gl.getExtension("WEBGL_lose_context")?.loseContext();
    for (const canvas of [this.surface, this.overlay]) canvas.width = canvas.height = 0;
  }
}

/** Centre a canvas in the panel on whole device pixels. Returns its size in device pixels. */
function fit(
  canvas: HTMLCanvasElement,
  w: number,
  h: number,
  width: number,
  height: number,
  dpr: number,
): [number, number] {
  const pw = Math.round(Math.min(w, width) * dpr);
  const ph = Math.round(Math.min(h, height) * dpr);
  if (canvas.width !== pw || canvas.height !== ph) {
    canvas.width = pw;
    canvas.height = ph;
    canvas.style.width = `${pw / dpr}px`;
    canvas.style.height = `${ph / dpr}px`;
  }
  const left = `${Math.round((w * dpr - pw) / 2) / dpr}px`;
  const top = `${Math.round((h * dpr - ph) / 2) / dpr}px`;
  if (canvas.style.left !== left) canvas.style.left = left;
  if (canvas.style.top !== top) canvas.style.top = top;
  return [pw, ph];
}

function disc(g: CanvasRenderingContext2D, p: Point, r: number) {
  g.beginPath();
  g.arc(p[0], p[1], r, 0, 2 * Math.PI);
  g.fill();
}

let files: Promise<[Blob, Uint16Array]> | null = null;

/** The compressed files are kept, so coming back to the Orbit view is instant. The decoded
 * image is 72 MB, so that is handed over to be closed as soon as the GPU has its copy. */
export async function loadGlobeAssets(): Promise<[ImageBitmap, Uint16Array]> {
  files ??= fetchAssets().catch((e: unknown) => {
    files = null; // let the next visit try again
    throw e;
  });
  const [blob, lights] = await files;
  // The texture is data (red: land, green: relief), so keep the browser's colour management off it
  const image = await createImageBitmap(blob, {
    colorSpaceConversion: "none",
    premultiplyAlpha: "none",
  });
  return [image, lights];
}

async function fetchAssets(): Promise<[Blob, Uint16Array]> {
  const [image, lights] = await Promise.all([fetch("/earth.jpg"), fetch("/lights.bin")]);
  if (!image.ok || !lights.ok) throw new Error("Globe assets are missing");
  return [await image.blob(), new Uint16Array(await lights.arrayBuffer())];
}
