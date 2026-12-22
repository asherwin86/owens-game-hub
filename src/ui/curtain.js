'use strict';
const $ = (id) => document.getElementById(id);
const stage = $('stage'), world = $('start-world');
let scene, from, calm, W = innerWidth, H = innerHeight;
addEventListener('resize', () => { W = innerWidth; H = innerHeight; });

// ---- shapes: outlines made of points around a centre, so a circle can turn into a window
const mix = (a, b, k) => a + (b - a) * k;
const mixRect = (a, b, k) => ({ x: mix(a.x, b.x, k), y: mix(a.y, b.y, k), w: mix(a.w, b.w, k), h: mix(a.h, b.h, k) });
const ease = (k) => 1 - (1 - k) ** 3;
const both = (k) => (k < 0.5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2);
const part = (t, a, b) => Math.min(1, Math.max(0, (t - a) / (b - a)));
/** How far from (cx, cy) to the side of a rectangle, going in direction (dx, dy). */
const reach = (r, cx, cy, dx, dy) => Math.min(dx > 1e-6 ? (r.x + r.w - cx) / dx : dx < -1e-6 ? (r.x - cx) / dx : 1e9, dy > 1e-6 ? (r.y + r.h - cy) / dy : dy < -1e-6 ? (r.y - cy) / dy : 1e9);
const ripple = (a, t) => Math.sin(a * 3 + t * 5) * 0.5 + Math.sin(a * 5 - t * 7) * 0.32 + Math.sin(a * 9 + t * 4) * 0.18;
/** Outline of a rectangle that starts as a circle (round 1) and can wobble. */
function outline(r, { cx, cy, round = 0, size = 0, wob = 0, t = 0 }) {
  const angles = Array.from({ length: 144 }, (_, i) => (i / 144) * Math.PI * 2 - Math.PI);
  for (const [x, y] of [[r.x, r.y], [r.x + r.w, r.y], [r.x + r.w, r.y + r.h], [r.x, r.y + r.h]]) angles.push(Math.atan2(y - cy, x - cx)); // keep the corners sharp
  angles.sort((a, b) => a - b);
  return 'M' + angles.map((a) => {
    const dx = Math.cos(a), dy = Math.sin(a);
    const d = Math.max(0, mix(reach(r, cx, cy, dx, dy), size, round) + wob * ripple(a, t));
    return `${(cx + dx * d).toFixed(1)} ${(cy + dy * d).toFixed(1)}`;
  }).join('L') + 'Z';
}
const middle = (r) => ({ cx: r.x + r.w / 2, cy: r.y + r.h / 2 });
const clip = (d) => { stage.style.clipPath = d ? `path(evenodd, "${d}")` : ''; };
const edge = (id, d, colour, width) => { const p = $(id); p.setAttribute('d', width > 0.4 ? d : ''); p.style.stroke = colour; p.style.strokeWidth = width; };

/** Runs draw(0..1) every frame for so many seconds. */
const play = (secs, draw) => new Promise((done) => {
  const t0 = performance.now();
  const step = (now) => { const k = Math.min(1, Math.max(0, (now - t0) / 1000 / secs)); draw(k, (now - t0) / 1000); if (k < 1) requestAnimationFrame(step); else done(); };
  requestAnimationFrame(step);
});
const sound = (name, gain) => { if (!scene.volume) return; const a = new Audio(`../../assets/sfx/${name}.wav`); a.volume = Math.min(1, scene.volume * gain); a.play().catch(() => {}); };

// ---- the steps, in order
async function set(d) {
  ({ scene, from } = d);
  calm = scene.calm || matchMedia('(prefers-reduced-motion: reduce)').matches;
  const css = document.documentElement.style;
  css.setProperty('--accent', scene.accent);
  css.setProperty('--accent-ink', scene.accentInk);
  Effects.enable(!calm);
  Effects.stage([0.5, 0.56]);
  Effects.flood({ color: scene.accent, ring: scene.accent, accent: scene.color, ink: scene.accentInk, fx: scene.fx });
  $('start-text').textContent = `Loading ${scene.title}`;
  let art;
  if (scene.moving) {
    art = Object.assign(document.createElement('video'), { src: `../../assets/previews/${scene.id}.webm`, loop: true, muted: true, playsInline: true });
    await new Promise((r) => { art.addEventListener('canplay', r, { once: true }); art.addEventListener('error', r, { once: true }); setTimeout(r, 1200); });
    if (art.duration) art.currentTime = (scene.time + (Date.now() - scene.at) / 1000) % art.duration; // carry on from where the hub's world is
    art.play().catch(() => {});
  } else art = Object.assign(new Image(), { src: `../../assets/previews/${scene.id}.webp`, alt: '' });
  art.className = 'toy';
  world.append(art);
  await document.fonts.load('900 40px Archivo').catch(() => {});
  curtain.say('ready');
}

const everywhere = () => ({ x: -70, y: -70, w: W + 140, h: H + 140 }); // a bit past the edges, so the wobble never shows a gap
const shape = (k, t) => { const r = mixRect(from, everywhere(), k); return outline(r, { ...middle(r), wob: 34 * Math.sin(Math.PI * k), t }); };

function grow() {
  stage.classList.add('up');
  if (calm) { stage.animate({ opacity: [0, 1] }, 200); document.body.classList.add('waiting'); return; }
  // The world and its name start exactly where they are in the hub, then move to the middle of the screen.
  for (const [n, r] of [[world, scene.world], [$('start-text'), scene.text]]) {
    if (!r) continue;
    const b = n.getBoundingClientRect(), x = from.x + r.x + r.w / 2 - b.x - b.width / 2, y = from.y + r.y + r.h / 2 - b.y - b.height / 2;
    n.animate({ transform: [`translate(${x}px, ${y}px) scale(${r.w / b.width})`, 'none'] }, { duration: 620, easing: 'cubic-bezier(.3, 1.2, .5, 1)', fill: 'backwards' });
  }
  play(0.5, (k, t) => { const d = shape(ease(k), t); clip(k < 1 ? d : ''); edge('edge-out', d, scene.color, 30 * Math.sin(Math.PI * k)); })
    .then(() => document.body.classList.add('waiting'));
  setTimeout(() => document.body.classList.add('slow'), 9000);
}

function moved() { // the game opened on another screen, so carry on over there
  stage.animate({ opacity: [0, 1] }, 250);
  if (!calm) $('show').animate({ transform: ['scale(.7)', 'none'] }, { duration: 500, easing: 'cubic-bezier(.3, 1.4, .5, 1)' });
}

async function reveal({ to }) {
  document.body.classList.remove('waiting', 'slow');
  if (calm || !to) {
    await stage.animate({ opacity: [1, 0] }, { duration: calm ? 300 : 450, fill: 'forwards' }).finished;
    return curtain.say('done');
  }
  sound('open', 1);
  const at = world.getBoundingClientRect(), c = { cx: at.x + at.width / 2, cy: at.y + at.height * 0.56 }, end = middle(to);
  const full = to.x < 3 && to.y < 3 && to.w > W - 6 && to.h > H - 6;
  // Fly down into the little world…
  world.style.transformOrigin = '50% 56%';
  world.animate([{ transform: 'scale(1)' }, { transform: 'scale(.9)', offset: 0.16, easing: 'cubic-bezier(.5, 0, .9, .5)' }, { transform: 'scale(5)' }], { duration: 1050, fill: 'forwards' });
  $('start-text').animate({ transform: ['none', 'translateY(70vh)'], opacity: [1, 0] }, { duration: 420, easing: 'cubic-bezier(.5, 0, .9, .4)', fill: 'forwards' });
  Effects.flood({ color: scene.color, ring: scene.color, accent: scene.accent, ink: scene.ink, fx: scene.fx, from: [c.cx / W, c.cy / H] });
  // …which opens like a doorway onto the real game, and settles exactly on its window.
  const R = Math.hypot(to.w, to.h) * 0.42;
  await play(full ? 1.25 : 1.45, (k, t) => {
    const open = part(k, 0.2, full ? 1 : 0.8), square = both(part(open, 0.45, 1)), size = R * open ** 2.2;
    const hole = outline(to, { cx: mix(c.cx, end.cx, square), cy: mix(c.cy, end.cy, square), round: 1 - square, size, wob: Math.min(size * 0.3, 46) * (1 - square), t });
    const away = both(part(k, 0.6, 1)); // for a game in a window, the rest of the scene folds in around it
    const outer = full ? `M-9 -9H${W + 9}V${H + 9}H-9Z` : outline(mixRect(everywhere(), to, away), { ...end, wob: 0 });
    clip(open > 0 ? outer + hole : '');
    edge('edge-in', hole, scene.accent, open > 0 ? Math.min(size * 0.5, 34) * (1 - square ** 3) : 0);
    edge('edge-out', outer, scene.accent, full ? 0 : 12 * Math.sin(Math.PI * away));
  });
  curtain.say('done');
}

async function shrink() {
  document.body.classList.remove('waiting', 'slow');
  if (calm) await stage.animate({ opacity: [1, 0] }, { duration: 250, fill: 'forwards' }).finished;
  else await play(0.42, (k, t) => { const d = shape(1 - ease(k), t); clip(d); edge('edge-out', d, scene.color, 30 * Math.sin(Math.PI * k)); });
  curtain.say('done');
}

$('skip').addEventListener('click', () => curtain.say('skip'));
curtain.on((d) => ({ set, grow, moved, reveal, shrink })[d.step]?.(d));
