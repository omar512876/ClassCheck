(() => {
  const root = document.documentElement;
  root.classList.add('js');
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;

  const targets = document.querySelectorAll('[data-reveal],[data-count],.meter__fill');
  const idle = document.querySelectorAll('[data-idle]');
  const decimals = el => (el.dataset.count.split('.')[1] || '').length;

  // Count-up: the final value is already in the HTML (works without JS and for screen readers).
  const countUp = el => {
    const end = parseFloat(el.dataset.count);
    if (isNaN(end)) return;
    const dec = decimals(el), t0 = performance.now(), dur = 600;
    const tick = now => {
      const p = Math.min((now - t0) / dur, 1);
      el.textContent = (end * (1 - Math.pow(1 - p, 3))).toFixed(dec);
      if (p < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  };

  if (reduce || !('IntersectionObserver' in window)) {
    targets.forEach(el => el.classList.add('in'));
  } else {
    targets.forEach(el => { if (el.dataset.count) el.textContent = (0).toFixed(decimals(el)); });
    const io = new IntersectionObserver(entries => {
      entries.forEach(e => {
        if (!e.isIntersecting) return;
        e.target.classList.add('in');
        if (e.target.dataset.count) countUp(e.target);
        io.unobserve(e.target);               // run once, then stop observing
      });
    }, { threshold: 0.15 });
    targets.forEach(el => io.observe(el));

    // Idle loops run only while visible
    const io2 = new IntersectionObserver(entries =>
      entries.forEach(e => e.target.classList.toggle('is-idle', e.isIntersecting)));
    idle.forEach(el => io2.observe(el));
  }

  // Tap or click the mascot: one hop
  document.addEventListener('click', e => {
    const w = e.target.closest('.mascot-wrap');
    if (!w || reduce) return;
    w.classList.remove('is-hop'); void w.offsetWidth; w.classList.add('is-hop');
  });
  document.addEventListener('animationend', e => {
    if (e.target.classList && e.target.classList.contains('mascot-wrap')) e.target.classList.remove('is-hop');
  });

  // Busy state for forms marked data-loading (no disabling, so form data is never lost)
  document.addEventListener('submit', e => {
    const f = e.target;
    if (!f.matches || !f.matches('[data-loading]')) return;
    if (f.dataset.busy) { e.preventDefault(); return; }
    f.dataset.busy = '1';
    const b = f.querySelector('[type=submit]');
    if (b) { b.classList.add('is-loading'); b.setAttribute('aria-busy', 'true'); }
    const panel = document.getElementById('loading');
    if (panel) panel.hidden = false;
  });
  // Back/forward cache: reset the busy state
  addEventListener('pageshow', e => {
    if (!e.persisted) return;
    document.querySelectorAll('[data-loading]').forEach(f => {
      delete f.dataset.busy;
      const b = f.querySelector('[type=submit]');
      if (b) { b.classList.remove('is-loading'); b.removeAttribute('aria-busy'); }
    });
    const panel = document.getElementById('loading');
    if (panel) panel.hidden = true;
  });
})();
