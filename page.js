// The little worlds move while they're on screen. Safari can't show see-through videos, so it keeps the pictures.
const safari = /^((?!chrome|android|crios|fxios).)*safari/i.test(navigator.userAgent) || /iPad|iPhone|iPod/.test(navigator.userAgent);
if (!safari && !matchMedia('(prefers-reduced-motion: reduce)').matches && 'IntersectionObserver' in window) {
  const seen = new IntersectionObserver((list) => {
    for (const { target: box, isIntersecting } of list) {
      let v = box.querySelector('video');
      if (isIntersecting && !v) {
        const img = box.querySelector('img');
        v = Object.assign(document.createElement('video'), { src: img.dataset.video, loop: true, muted: true, playsInline: true });
        v.setAttribute('aria-hidden', 'true');
        v.style.opacity = 0;
        v.addEventListener('playing', () => { v.style.opacity = 1; img.style.opacity = 0; }, { once: true });
        box.append(v);
      }
      if (v) isIntersecting ? v.play().catch(() => {}) : v.pause();
    }
  }, { rootMargin: '80px' });
  for (const box of document.querySelectorAll('.world')) seen.observe(box);
}

// Phones open their own share menu. Everything else copies the link.
const share = document.getElementById('share'), label = share.textContent;
share.addEventListener('click', async () => {
  const url = document.querySelector('meta[property="og:url"]').content;
  if (navigator.share && matchMedia('(pointer: coarse)').matches) { navigator.share({ title: document.title, url }).catch(() => {}); return; }
  try { await navigator.clipboard.writeText(url); share.textContent = 'Link copied'; } catch { share.textContent = url; }
  setTimeout(() => { share.textContent = label; }, 4000);
});

// Go straight to the newest installer. If GitHub doesn't answer, the button still opens the download page.
fetch('https://api.github.com/repos/asherwin86/owens-game-hub/releases/latest').then((r) => r.json()).then((r) => {
  const exe = r.assets?.find((a) => a.name.endsWith('.exe'));
  if (exe) document.getElementById('download').href = exe.browser_download_url;
}).catch(() => {});

// Low Orbit runs on Owen's PC and plays in your browser, so its panel asks that PC if there's room. If it doesn't answer, it's off, and the panel offers the Windows game, or on a phone, to look again.
const live = document.getElementById('live');
if (live) {
  const go = live.querySelector('.go span'), arrow = live.querySelector('.go path'), note = live.querySelector('em');
  const phone = matchMedia('(hover: none) and (pointer: coarse)').matches;
  const off = { href: live.href, d: arrow.getAttribute('d'), go: go.textContent };
  const time = (m) => (m === 60 ? 'an hour' : m % 60 === 0 ? `${m / 60} hours` : m === 1 ? 'a minute' : `${m} minutes`);
  const show = (s) => {
    const on = Boolean(s && s.open);
    live.href = on ? live.dataset.live : off.href;
    arrow.setAttribute('d', on ? 'M7 4.5v15l12-7.5z' : off.d);
    arrow.closest('svg').style.display = !on && phone ? 'none' : '';
    go.textContent = !on ? (phone ? 'Check again' : off.go) : s.free > 0 ? 'Play' : 'Join the line';
    note.textContent = !on ? "You can play it right here when Owen's PC is on. It's off now, " + (phone ? 'so try again later' : 'but the Windows game is free')
      : s.free > 0 ? `On now, with room for ${s.free === 1 ? 'one more' : `${s.free} people`}. Phone, tablet or computer, ${time(s.minutes)} each a day`
      : `Everyone's place is taken right now${s.waiting ? `, and ${s.waiting === 1 ? '1 person is' : `${s.waiting} people are`} waiting` : ''}. You'll get in when there's room`;
  };
  const ask = async () => {
    let s = null;
    try { const r = await fetch(live.dataset.live + 'live', { signal: AbortSignal.timeout(8000) }); if (r.ok) s = await r.json(); } catch { /* it's off */ }
    show(s);
  };
  live.addEventListener('click', (e) => { if (phone && live.href === off.href) { e.preventDefault(); note.textContent = 'Checking...'; setTimeout(ask, 400); } });
  ask();
  setInterval(() => { if (!document.hidden) ask(); }, 30000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) ask(); });
}
