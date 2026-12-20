(function () {
  var reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ---- custom cursor ring (desktop mouse only)
  if (matchMedia('(pointer: fine)').matches && !reduce) {
    var ring = document.createElement('div'), dot = document.createElement('div');
    ring.className = 'cursor-ring'; dot.className = 'cursor-dot';
    document.body.appendChild(ring); document.body.appendChild(dot);
    var x = -100, y = -100, rx = -100, ry = -100;
    addEventListener('mousemove', function (e) { x = e.clientX; y = e.clientY; dot.style.transform = 'translate(' + x + 'px,' + y + 'px)'; document.documentElement.classList.add('has-cursor'); }, { passive: true });
    (function loop() { rx += (x - rx) * 0.18; ry += (y - ry) * 0.18; ring.style.transform = 'translate(' + rx.toFixed(1) + 'px,' + ry.toFixed(1) + 'px)'; requestAnimationFrame(loop); })();
    var HOT = 'a, button, .btn, summary, label, select, .sec, .glow, .badge-tile, [role=button]';
    document.addEventListener('mouseover', function (e) {
      var t = e.target.closest ? e.target : e.target.parentElement;
      var field = !!t.closest('input, textarea');
      dot.classList.toggle('off', field);
      if (field) { ring.className = 'cursor-ring off'; }
      else if (t.closest(HOT)) { ring.className = 'cursor-ring hot'; }
      else ring.className = 'cursor-ring';
    });
    document.addEventListener('mousedown', function () { ring.classList.add('down'); });
    document.addEventListener('mouseup', function () { ring.classList.remove('down'); });
    document.addEventListener('mouseleave', function () { ring.style.opacity = 0; dot.style.opacity = 0; });
    document.addEventListener('mouseenter', function () { ring.style.opacity = 1; dot.style.opacity = 1; });
  }

  // ---- navbar search: filter panel opens when the box gets focus, closes on outside click / Esc
  document.querySelectorAll('.nav-search').forEach(function (f) {
    f.addEventListener('focusin', function () { f.classList.add('open'); });
    document.addEventListener('mousedown', function (e) { if (!f.contains(e.target)) f.classList.remove('open'); });
    f.addEventListener('keydown', function (e) { if (e.key === 'Escape') { f.classList.remove('open'); document.activeElement.blur(); } });
  });

  // ---- headings revealed word by word
  var heads = document.querySelectorAll('.split');
  heads.forEach(function (h) {
    var words = h.textContent.trim().split(/\s+/); h.setAttribute('aria-label', h.textContent.trim()); h.textContent = '';
    words.forEach(function (w, i) {
      var o = document.createElement('span'); o.className = 'w'; o.setAttribute('aria-hidden', 'true');
      var n = document.createElement('span'); n.textContent = w; n.style.transitionDelay = (i * 70) + 'ms'; o.appendChild(n);
      h.appendChild(o); h.appendChild(document.createTextNode(' '));
    });
  });
  if (heads.length) {
    var io = new IntersectionObserver(function (es) { es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } }); }, { threshold: 0.4 });
    heads.forEach(function (h) { io.observe(h); });
  }

  // ---- ring + badge tiles on the progress page
  document.querySelectorAll('.game-card').forEach(function (c) { setTimeout(function () { c.classList.add('go'); }, 150); });

  // ---- celebration: confetti + flying hour token
  var cel = document.querySelector('.alert.celebrate');
  if (cel && !reduce) {
    var cv = document.createElement('canvas'); cv.className = 'confetti'; document.body.appendChild(cv);
    var ctx = cv.getContext('2d'), W = cv.width = innerWidth, H = cv.height = innerHeight;
    var cols = ['#f59e0b', '#0f766e', '#14b8a6', '#14213d', '#fcd34d', '#6366f1'], P = [];
    for (var i = 0; i < 150; i++) P.push({ x: W / 2 + (Math.random() - .5) * 200, y: H * 0.35, vx: (Math.random() - .5) * 16, vy: -Math.random() * 15 - 4, s: 6 + Math.random() * 7, r: Math.random() * 6, vr: (Math.random() - .5) * .4, c: cols[i % cols.length] });
    var t0 = performance.now();
    (function tick(t) {
      ctx.clearRect(0, 0, W, H);
      P.forEach(function (p) { p.vy += 0.38; p.vx *= 0.99; p.x += p.vx; p.y += p.vy; p.r += p.vr; ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.r); ctx.fillStyle = p.c; ctx.fillRect(-p.s / 2, -p.s / 4, p.s, p.s / 2); ctx.restore(); });
      if (t - t0 < 3200) requestAnimationFrame(tick); else cv.remove();
    })(t0);
    var pill = document.querySelector('.wallet-pill');
    if (pill) {
      var tok = document.createElement('div'); tok.className = 'fly-token'; tok.textContent = '1h'; document.body.appendChild(tok);
      var b = pill.getBoundingClientRect();
      tok.style.transform = 'translate(' + (innerWidth / 2 - 28) + 'px,' + (innerHeight * 0.4) + 'px) scale(1.6)';
      requestAnimationFrame(function () { requestAnimationFrame(function () {
        tok.style.transform = 'translate(' + (b.left + b.width / 2 - 28) + 'px,' + (b.top + b.height / 2 - 28) + 'px) scale(.5)'; tok.style.opacity = '.9';
      }); });
      setTimeout(function () { tok.remove(); pill.classList.add('bump'); }, 1300);
    }
  }
})();
