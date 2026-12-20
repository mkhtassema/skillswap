// Instant form validation (the server re-checks everything): messages are translated via data-v-* on <body>.
(function () {
  var B = document.body.dataset, NAME = /^[A-Za-zÀ-ɏЀ-ӿӨөҒғҚқҢңҰұҺһӘәІі']([A-Za-zÀ-ɏЀ-ӿӨөҒғҚқҢңҰұҺһӘәІі' \-])*$/;
  var EMAIL = /^[^\s@]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$/;
  function msgFor(el) {
    var v = el.value, len = v.length, r = el.dataset.rule || '';
    if (el.required && !v.trim()) return B.vRequired;
    if (!v) return '';
    if (el.minLength > 0 && len < el.minLength) return B.vMinlength.replace('{n}', el.minLength);
    if (el.maxLength > 0 && len > el.maxLength) return B.vMaxlength.replace('{n}', el.maxLength);
    if (el.pattern && !new RegExp('^(?:' + el.pattern + ')$').test(v)) return el.dataset.msgPattern || B.vRequired;
    if (r === 'name' && !(NAME.test(v.trim()) && v.trim().length >= 2)) return B.vName;
    if (r === 'email' && !EMAIL.test(v.trim())) return B.vEmail;
    if (r === 'password' && !(/[^\W\d_]/.test(v) && /\d/.test(v))) return B.vPwmix;
    if (r === 'future' && new Date(v) <= new Date()) return B.vFuture;
    if (el.dataset.match) { var o = document.getElementById(el.dataset.match); if (o && o.value !== v) return B.vMismatch; }
    return '';
  }
  function show(el, m) {
    var anchor = el.closest('.input-wrap') || el, host = anchor.parentElement;
    var box = host.querySelector('.fv-msg[data-for="' + el.id + '"]');
    if (!box) { box = document.createElement('div'); box.className = 'fv-msg'; box.dataset.for = el.id; anchor.insertAdjacentElement('afterend', box); }
    box.textContent = m; box.style.display = m ? '' : 'none';
    el.classList.toggle('is-invalid', !!m); el.classList.toggle('is-valid', !m && !!el.value);
    if (m || el.value) host.querySelectorAll('.text-danger').forEach(function (n) { n.style.display = 'none'; });
  }
  function check(el) { show(el, msgFor(el)); return !msgFor(el); }

  document.querySelectorAll('form[novalidate]').forEach(function (form) {
    var fields = Array.prototype.slice.call(form.querySelectorAll('input:not([type=hidden]):not([type=checkbox]):not([type=file]):not([type=radio]), textarea, select'));
    fields.forEach(function (el) {
      if (!el.id) return;
      var touched = false;
      el.addEventListener('blur', function () { touched = true; check(el); });
      el.addEventListener('input', function () {
        if (touched || el.classList.contains('is-invalid')) check(el);
        if (el.dataset.rule === 'password') { strength(el); var m = form.querySelector('[data-match="' + el.id + '"]'); if (m && m.value) check(m); }
        if (el.dataset.match) matchNote(el);
      });
    });
    form.addEventListener('submit', function (e) {
      var bad = null; fields.forEach(function (el) { if (el.id && el.dataset.rule !== 'password-login' && !check(el) && !bad) bad = el; });
      if (bad) { e.preventDefault(); bad.focus(); return; }
      var btn = form.querySelector('button[type=submit]'); if (btn) { setTimeout(function () { btn.disabled = true; btn.classList.add('busy'); }, 0); }
    });
  });

  // password: show/hide + strength meter
  document.querySelectorAll('input[type=password]').forEach(function (inp) {
    var wrap = document.createElement('div'); wrap.className = 'input-wrap'; inp.parentNode.insertBefore(wrap, inp); wrap.appendChild(inp);
    var t = document.createElement('button'); t.type = 'button'; t.className = 'pw-toggle'; t.textContent = B.vShow; t.tabIndex = -1;
    t.addEventListener('click', function () { var h = inp.type === 'password'; inp.type = h ? 'text' : 'password'; t.textContent = h ? B.vHide : B.vShow; });
    wrap.appendChild(t);
  });
  function strength(el) {
    var v = el.value, s = 0; if (v.length >= 8) s++; if (v.length >= 12) s++; if (/[^\W\d_]/.test(v) && /\d/.test(v)) s++; if (/[A-Z]/.test(v) && /[a-z]/.test(v)) s++; if (/[^\w\s]/.test(v)) s++;
    var host = (el.closest('.input-wrap') || el).parentElement, bar = host.querySelector('.pw-meter'); if (!bar) { bar = document.createElement('div'); bar.className = 'pw-meter'; bar.innerHTML = '<i></i><span></span>'; (el.closest('.input-wrap') || el).insertAdjacentElement('afterend', bar); }
    var lvl = !v ? 0 : s <= 2 ? 1 : s <= 3 ? 2 : 3; bar.dataset.l = lvl;
    bar.querySelector('span').textContent = lvl ? [B.vWeak, B.vOk, B.vStrong][lvl - 1] : '';
  }
  function matchNote(el) {
    var host = (el.closest('.input-wrap') || el).parentElement, o = document.getElementById(el.dataset.match), n = host.querySelector('.match-ok');
    if (!n) { n = document.createElement('div'); n.className = 'match-ok'; (el.closest('.input-wrap') || el).insertAdjacentElement('afterend', n); }
    n.textContent = o && el.value && el.value === o.value ? '✓ ' + B.vMatchok : '';
  }
  // server-side errors: highlight the field too
  document.querySelectorAll('.text-danger.small').forEach(function (e) { var f = e.parentElement.querySelector('input,textarea,select'); if (f) f.classList.add('is-invalid'); });
})();
