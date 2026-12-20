(function () {
  // reveal on scroll
  var io = new IntersectionObserver(function (es) {
    es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } });
  }, { threshold: 0.15 });
  document.querySelectorAll('.reveal').forEach(function (el) { io.observe(el); });

  // scroll story: 4 steps driven by scroll position
  var story = document.getElementById('story');
  if (story) {
    var steps = story.querySelectorAll('.story-step'), dots = story.querySelectorAll('.story-dots i');
    var chips = story.querySelectorAll('.chip');
    chips.forEach(function (c, i) {
      var a = (i / chips.length) * Math.PI * 2 - Math.PI / 2;
      c.style.setProperty('--cx', Math.cos(a).toFixed(3)); c.style.setProperty('--cy', Math.sin(a).toFixed(3));
    });
    var cur = 0;
    function upd() {
      var r = story.getBoundingClientRect(), total = r.height - window.innerHeight;
      var p = Math.min(1, Math.max(0, -r.top / total));
      var s = r.top > window.innerHeight * 0.5 ? 0 : Math.min(4, Math.floor(p * 4) + 1);
      if (s === cur) return; cur = s;
      story.dataset.s = s;
      steps.forEach(function (el, i) { el.classList.toggle('on', i + 1 === s); el.classList.toggle('past', i + 1 < s); });
      dots.forEach(function (d, i) { d.classList.toggle('on', i + 1 === s); });
    }
    window.addEventListener('scroll', upd, { passive: true }); window.addEventListener('resize', upd); upd();
  }

  // category wheel
  var svg = document.getElementById('wheel'), data = document.querySelectorAll('#wheelData li');
  if (svg && data.length) {
    var NS = 'http://www.w3.org/2000/svg', cx = 220, cy = 220, R = 205, r = 80, n = data.length, panel = document.getElementById('wheelPanel');
    function pt(rad, a) { return (cx + rad * Math.cos(a)).toFixed(1) + ' ' + (cy + rad * Math.sin(a)).toFixed(1); }
    var secs = [];
    data.forEach(function (li, i) {
      var a0 = (i / n) * 2 * Math.PI - Math.PI / 2, a1 = ((i + 1) / n) * 2 * Math.PI - Math.PI / 2, big = a1 - a0 > Math.PI ? 1 : 0;
      var path = document.createElementNS(NS, 'path');
      path.setAttribute('d', 'M' + pt(R, a0) + ' A' + R + ' ' + R + ' 0 ' + big + ' 1 ' + pt(R, a1) + ' L' + pt(r, a1) + ' A' + r + ' ' + r + ' 0 ' + big + ' 0 ' + pt(r, a0) + ' Z');
      path.setAttribute('class', 'sec'); svg.appendChild(path);
      var am = (a0 + a1) / 2, t = document.createElementNS(NS, 'text');
      t.setAttribute('class', 'lbl'); t.setAttribute('x', (cx + 142 * Math.cos(am)).toFixed(1)); t.setAttribute('y', (cy + 142 * Math.sin(am) + 6).toFixed(1));
      t.textContent = li.dataset.name; svg.appendChild(t);
      function on() {
        secs.forEach(function (o) { o.p.classList.remove('hot'); o.t.classList.remove('hot'); });
        path.classList.add('hot'); t.classList.add('hot'); panel.classList.add('live');
        panel.innerHTML = '<h4>' + li.dataset.name + '</h4>' + li.innerHTML.replace(/<a /g, '<a class="sk" ');
      }
      path.addEventListener('mouseenter', on); path.addEventListener('focus', on); path.addEventListener('click', on);
      secs.push({ p: path, t: t });
    });
    var hub = document.createElementNS(NS, 'circle'); hub.setAttribute('cx', cx); hub.setAttribute('cy', cy); hub.setAttribute('r', r - 14); hub.setAttribute('class', 'hub'); svg.appendChild(hub);
    var ht = document.createElementNS(NS, 'text'); ht.setAttribute('x', cx); ht.setAttribute('y', cy + 10); ht.setAttribute('class', 'hubt'); svg.appendChild(ht);
    var hg = document.createElementNS(NS, 'g'); hg.setAttribute('transform', 'translate(' + (cx - 22) + ' ' + (cy - 22) + ') scale(1.83)'); hg.setAttribute('class', 'hubicon');
    hg.setAttribute('fill', 'none'); hg.setAttribute('stroke', '#0f766e'); hg.setAttribute('stroke-width', '2'); hg.setAttribute('stroke-linecap', 'round'); hg.setAttribute('stroke-linejoin', 'round'); hg.innerHTML = (document.getElementById('hubIcon') || { innerHTML: '' }).innerHTML; svg.appendChild(hg);
    panel.innerHTML = '<p class="muted mb-0">' + document.getElementById('wheelHint').textContent + '</p>';
  }
})();

// hero parallax + cursor glow
(function () {
  var hero = document.getElementById('hero2');
  if (hero && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
    hero.addEventListener('mousemove', function (e) {
      var r = hero.getBoundingClientRect(), x = (e.clientX - r.left) / r.width - .5, y = (e.clientY - r.top) / r.height - .5;
      hero.querySelectorAll('.orb').forEach(function (o) { var d = +o.dataset.depth || 2; o.style.transform = 'translate(' + (-x * d * 14).toFixed(1) + 'px,' + (-y * d * 14).toFixed(1) + 'px)'; });
    });
  }
  document.querySelectorAll('.glow').forEach(function (c) {
    c.addEventListener('mousemove', function (e) { var r = c.getBoundingClientRect(); c.style.setProperty('--mx', (e.clientX - r.left) + 'px'); c.style.setProperty('--my', (e.clientY - r.top) + 'px'); });
  });
})();

// horizontal scroll for popular skills
(function () {
  var sec = document.getElementById('hscroll'), track = document.getElementById('hsTrack'), bar = document.getElementById('hsBar');
  if (!sec || !track) return;
  function size() {
    if (innerWidth < 900) { sec.style.height = 'auto'; track.style.transform = ''; return; }
    var dist = track.scrollWidth - track.parentElement.clientWidth;
    sec.style.height = (innerHeight * 0.55 + Math.max(dist, 0) + innerHeight * 0.45) + 'px';
    upd();
  }
  function upd() {
    if (innerWidth < 900) return;
    var r = sec.getBoundingClientRect(), dist = track.scrollWidth - track.parentElement.clientWidth, total = sec.offsetHeight - innerHeight;
    var p = Math.min(1, Math.max(0, -r.top / Math.max(total, 1)));
    track.style.transform = 'translateX(' + (-p * dist).toFixed(1) + 'px)'; bar.style.width = (p * 100) + '%';
  }
  addEventListener('scroll', upd, { passive: true }); addEventListener('resize', size); size(); setTimeout(size, 400);
})();
