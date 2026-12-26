'use strict';
// The colour flood behind everything (WebGL) and the floating bits that match each game (canvas).
const Effects = (() => {
  const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
  const calm = matchMedia('(prefers-reduced-motion: reduce)');
  const state = { on: true, a: hex('#FF8A3D'), b: hex('#FF8A3D'), ring: hex('#2B2F3A'), at: [0.5, 0.5], t0: -9, fx: 'dashes', ink: '#14161c', accent: '#2B2F3A', mx: 0, my: 0, mid: [0.72, 0.6], hush: 0.46 };
  const FLOOD = 0.95; // seconds

  // ---------- flood
  const cv = document.getElementById('flood');
  const gl = cv.getContext('webgl', { antialias: false, alpha: false, powerPreference: 'low-power' });
  let u = null;
  if (gl) {
    const make = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) console.error(gl.getShaderInfoLog(s)); return s; };
    const p = gl.createProgram();
    gl.attachShader(p, make(gl.VERTEX_SHADER, 'attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}'));
    gl.attachShader(p, make(gl.FRAGMENT_SHADER, `
      precision highp float;
      uniform vec2 size, at, mouse, spotlight; uniform vec3 a, b, ring; uniform float k, t, dpr;
      float h(vec2 p){return fract(sin(dot(p,vec2(41.3,289.1)))*43758.5453);}
      float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
      mat2 flip(mat2 m){return mat2(m[0][0],m[1][0],m[0][1],m[1][1]);}
      void main(){
        vec2 uv=gl_FragCoord.xy/size, asp=vec2(size.x/size.y,1.);
        float reach=length(max(at,1.-at)*asp)+.25;
        float d=length((uv-at)*asp);
        float ang=atan(uv.y-at.y,(uv.x-at.x)*asp.x);
        float w=(n(vec2(ang*2.2,t*1.6))-.5)*.13+(n(vec2(ang*6.,t*2.+9.))-.5)*.05;
        float e=k*reach+w*step(.001,1.-k);
        float px=2./size.y;
        vec3 c=mix(b,a,smoothstep(e-px,e+px,d));
        float band=.085*sin(3.14159*k);
        c=mix(c,ring,(1.-smoothstep(e-px,e+px,d))*smoothstep(e-band-px,e-band+px,d)*step(.001,band));
        // a printed-poster dot pattern that glows out from behind the little world
        vec2 g=gl_FragCoord.xy/dpr, cell=vec2(13.); mat2 r=mat2(.866,.5,-.5,.866);
        vec2 q=r*g/cell, id=floor(q)+.5;
        vec2 spot=(flip(r)*(id*cell))/(size/dpr);
        vec2 mid=spotlight+mouse*.02;
        float near=1.-smoothstep(.05,.62,length((spot-mid)*asp)*(.93+.07*sin(t*.7)));
        float dot_=1.-smoothstep(near*.47-.06,near*.47+.06,length(q-id));
        float lum=dot(c,vec3(.299,.587,.114));
        vec3 tint=lum>.5?mix(c,vec3(1.),.24):mix(c,vec3(1.),.09);
        c=mix(c,tint,dot_*near);
        gl_FragColor=vec4(c,1.);
      }`));
    gl.linkProgram(p);
    gl.useProgram(p);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(p, 'p');
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    u = Object.fromEntries(['size', 'at', 'mouse', 'spotlight', 'a', 'b', 'ring', 'k', 't', 'dpr'].map((x) => [x, gl.getUniformLocation(p, x)]));
  }

  // ---------- floating bits
  const c2 = document.getElementById('bits');
  const g = c2.getContext('2d');
  let dpr = 1, W = 0, H = 0;
  const size = () => {
    dpr = Math.min(2, devicePixelRatio || 1);
    W = innerWidth; H = innerHeight;
    for (const c of [cv, c2]) { c.width = W * dpr; c.height = H * dpr; }
    gl?.viewport(0, 0, cv.width, cv.height);
  };
  addEventListener('resize', size);
  size();

  const rr = (w, h, r) => { g.beginPath(); g.roundRect(-w / 2, -h / 2, w, h, r); };
  const disc = (r) => { g.beginPath(); g.arc(0, 0, r, 0, 7); };
  const SHAPES = {
    dashes: (s) => { rr(s * 2.4, s * 0.42, s * 0.08); g.fill(); },
    notes: (s) => { rr(s * 2, s * 1.05, s * 0.12); g.fill(); g.globalCompositeOperation = 'destination-out'; disc(s * 0.3); g.fill(); },
    clouds: (s) => { g.beginPath(); g.arc(-s * 0.8, 0, s * 0.55, 0, 7); g.arc(0, -s * 0.28, s * 0.8, 0, 7); g.arc(s * 0.85, 0, s * 0.6, 0, 7); g.rect(-s * 0.8, 0, s * 1.65, s * 0.54); g.fill(); },
    leaves: (s) => { g.beginPath(); g.moveTo(-s, 0); g.quadraticCurveTo(0, -s, s, 0); g.quadraticCurveTo(0, s, -s, 0); g.fill(); },
    bolts: (s) => { g.beginPath(); g.moveTo(s * 0.2, -s); g.lineTo(-s * 0.6, s * 0.15); g.lineTo(-s * 0.05, s * 0.15); g.lineTo(-s * 0.2, s); g.lineTo(s * 0.6, -s * 0.2); g.lineTo(s * 0.05, -s * 0.2); g.closePath(); g.fill(); },
    confetti: (s, i) => { if (i % 3 === 0) disc(s * 0.42); else if (i % 3 === 1) rr(s * 1.2, s * 0.42, 2); else { g.beginPath(); g.moveTo(0, -s * 0.6); g.lineTo(s * 0.55, s * 0.4); g.lineTo(-s * 0.55, s * 0.4); g.closePath(); } g.fill(); },
    checks: (s) => { const k = s * 0.55; for (let x = 0; x < 4; x++) for (let y = 0; y < 3; y++) if ((x + y) % 2) g.fillRect((x - 2) * k, (y - 1.5) * k, k, k); },
    coins: (s, i, t) => { g.scale(Math.abs(Math.cos(t * 1.4 + i)) * 0.92 + 0.08, 1); disc(s * 0.8); g.fill(); g.globalCompositeOperation = 'destination-out'; g.lineWidth = s * 0.12; disc(s * 0.55); g.stroke(); },
    stars: (s) => { g.beginPath(); g.moveTo(0, -s * 0.7); g.quadraticCurveTo(0, 0, s * 0.7, 0); g.quadraticCurveTo(0, 0, 0, s * 0.7); g.quadraticCurveTo(0, 0, -s * 0.7, 0); g.quadraticCurveTo(0, 0, 0, -s * 0.7); g.fill(); },
    cubes: (s) => { const a = g.globalAlpha, w = s * 0.78, h = s * 0.45; [[1, [[0, -s * 0.9], [w, -h], [0, 0], [-w, -h]]], [0.72, [[-w, -h], [0, 0], [0, s * 0.9], [-w, h]]], [0.45, [[w, -h], [0, 0], [0, s * 0.9], [w, h]]]].forEach(([k, p]) => { g.globalAlpha = a * k; g.beginPath(); p.forEach(([x, y]) => g.lineTo(x, y)); g.closePath(); g.fill(); }); },
    plugs: (s, i, t) => { rr(s * 1.05, s * 1.1, s * 0.32); g.fill(); for (const y of [-0.27, 0.27]) { g.beginPath(); g.roundRect(s * 0.5, s * y - s * 0.075, s * 0.5, s * 0.15, s * 0.05); g.fill(); } g.strokeStyle = g.fillStyle; g.lineWidth = s * 0.2; g.lineCap = 'round'; g.beginPath(); g.moveTo(-s * 0.5, 0); for (let k = 1; k <= 14; k++) g.lineTo(-s * (0.5 + k * 0.13), Math.sin(k * 0.62 + t * 2.4 + i) * s * 0.026 * k); g.stroke(); },
    sparks: (s) => { rr(s * 2.8, s * 0.14, s * 0.07); g.fill(); },
    balls: (s, i) => { disc(s * 0.62); g.fill(); g.globalCompositeOperation = 'destination-out'; g.lineWidth = s * 0.09; g.beginPath(); g.moveTo(-s, 0); g.quadraticCurveTo(0, (i % 2 ? 1 : -1) * s * 0.5, s, 0); g.moveTo(0, -s); g.lineTo(0, s); g.stroke(); },
  };
  // how each kind drifts: [x speed, y speed, spin]
  const DRIFT = { dashes: [120, 55, 0], sparks: [330, 150, 0], clouds: [16, 0, 0], stars: [-7, 0, 0.1], notes: [10, 34, 0.7], leaves: [26, 30, 0.8], bolts: [0, -20, 0.15], confetti: [6, 36, 1], checks: [22, 10, 0.12], coins: [0, 32, 0], cubes: [8, -16, 0], balls: [12, 26, 0.7], plugs: [9, -15, 0.22] };
  const seed = (i, k) => { const x = Math.sin(i * 127.1 + k * 311.7) * 43758.5453; return x - Math.floor(x); };
  // Drawn on their own little canvas, so holes punched in a shape don't show through others.
  let bits = [];
  const refill = () => { bits = Array.from({ length: 24 }, (_, i) => ({ x: seed(i, 1), y: seed(i, 2), z: 0.35 + seed(i, 3) * 0.9, r: seed(i, 4) * 6.28, i })); };
  refill();
  const born = { t: -9 };

  function drawBits(t, dt) {
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, W, H);
    if (!state.on) return;
    const [vx, vy, spin] = DRIFT[state.fx] || DRIFT.confetti;
    const fade = Math.min(1, Math.max(0, (t - born.t - 0.25) * 1.6));
    const slant = state.fx === 'dashes' || state.fx === 'sparks' ? 0.43 : 0;
    for (const b of bits) {
      b.x += (vx * b.z * dt) / W;
      b.y += (vy * b.z * dt) / H;
      const m = 0.12;
      b.x = ((b.x + m) % (1 + 2 * m) + 1 + 2 * m) % (1 + 2 * m) - m;
      b.y = ((b.y + m) % (1 + 2 * m) + 1 + 2 * m) % (1 + 2 * m) - m;
      const px = b.x * W + state.mx * 26 * b.z, py = b.y * H + state.my * 26 * b.z + Math.sin(t * 0.8 + b.r) * 8;
      const quiet = b.x < state.hush ? 0.3 : 1; // keep it calm behind the words
      const s = (10 + 17 * b.z) * (state.fx === 'clouds' ? 2 : 1) * (state.fx === 'stars' ? 0.6 : 1);
      g.save();
      g.translate(px, py);
      g.rotate(slant || (spin ? b.r + t * spin * (b.i % 2 ? 1 : -1) * 0.6 : 0));
      const strong = b.i % 3 === 0;
      g.fillStyle = strong ? state.accent : state.fx === 'clouds' || state.ink !== '#14161c' ? '#ffffff' : state.ink;
      if (state.fx === 'clouds') g.fillStyle = '#ffffff';
      g.globalAlpha = fade * quiet * (strong && state.fx !== 'clouds' ? 0.75 : 0.2) * Math.min(1, 0.5 + b.z * 0.5);
      SHAPES[state.fx]?.(s, b.i, t);
      g.restore();
    }
  }

  let last = performance.now() / 1000, slow = 0;
  function frame(ms) {
    requestAnimationFrame(frame);
    if (document.hidden || state.rest) return;
    const t = ms / 1000, dt = Math.min(0.05, Math.max(0, t - last));
    const moving = t - state.t0 < FLOOD + 0.1;
    // Between floods, half speed is plenty and keeps the PC cool.
    if (!moving && (slow ^= 1)) return;
    last = t;
    const k = Math.min(1, Math.max(0, (t - state.t0) / FLOOD));
    const e = state.on && !calm.matches ? 1 - (1 - k) ** 3 : 1;
    if (gl) {
      gl.uniform2f(u.size, cv.width, cv.height);
      gl.uniform2f(u.at, state.at[0], 1 - state.at[1]);
      gl.uniform2f(u.mouse, state.mx, -state.my);
      gl.uniform2f(u.spotlight, state.mid[0], state.mid[1]);
      gl.uniform3fv(u.a, state.a);
      gl.uniform3fv(u.b, state.b);
      gl.uniform3fv(u.ring, state.ring);
      gl.uniform1f(u.k, e);
      gl.uniform1f(u.t, state.on ? t % 1000 : 0);
      gl.uniform1f(u.dpr, dpr);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    }
    drawBits(t, calm.matches ? 0 : dt);
  }
  requestAnimationFrame(frame);

  addEventListener('pointermove', (e) => { state.mx = e.clientX / innerWidth - 0.5; state.my = e.clientY / innerHeight - 0.5; });

  return {
    /** Flood the window with a colour, starting from a point (0..1, 0..1). */
    flood({ color, ring, from, fx, ink, accent }) {
      state.a = state.b;
      state.b = hex(color);
      state.ring = hex(ring || accent || color);
      state.at = from || [0.5, 0.5];
      state.t0 = performance.now() / 1000;
      if (fx && fx !== state.fx) { state.fx = fx; born.t = state.t0; }
      if (ink) state.ink = ink;
      if (accent) state.accent = accent;
    },
    enable(on) { state.on = on; },
    rest(on) { state.rest = on; },
    /** For a scene with no words on the left: glow from this point, and let the bits show everywhere. */
    stage(mid) { state.mid = mid; state.hush = 0; },
  };
})();
