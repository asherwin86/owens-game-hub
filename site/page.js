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
