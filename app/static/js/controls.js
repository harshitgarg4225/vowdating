// Tap, slide or step instead of typing.
// Every control here is a plain input underneath (see templates/_fields.html), so a page still posts without this file.
(function () {
  function each(sel, fn, root) { [].forEach.call((root || document).querySelectorAll(sel), fn); }
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; }
  function changed(input) { input.dispatchEvent(new Event('input', { bubbles: true })); }
  function list(raw) { try { return JSON.parse(raw || '[]'); } catch (e) { return []; } }
  function feet(inches) { return T('%(ft)s ft %(inch)s in', { ft: Math.floor(inches / 12), inch: inches % 12 }); }

  // chips: tapping the chosen chip again clears it, unless an answer is needed
  each('.seg, .opts', function (group) {
    each('input[type=radio]', function (r) {
      r.dataset.was = r.checked ? '1' : '';
      r.addEventListener('click', function () {
        if (r.dataset.was && !r.required) { r.checked = false; r.dataset.was = ''; changed(r); return; }
        each('input[type=radio]', function (o) { o.dataset.was = ''; }, group);
        r.dataset.was = '1';
      });
    }, group);
  });

  // steppers: minus, a number, plus
  each('.stepper', function (box) {
    var input = box.querySelector('input');
    each('button[data-step]', function (b) {
      b.addEventListener('click', function () {
        var step = +b.dataset.step, min = input.min === '' ? -1e9 : +input.min, max = input.max === '' ? 1e9 : +input.max;
        var next = input.value === '' ? (step > 0 ? Math.max(min, 1) : Math.max(min, 0)) : +input.value + step;
        input.value = Math.min(max, Math.max(min, next));
        changed(input);
      });
    }, box);
  });

  // a slider that stores centimetres but is dragged in whole inches
  function inches(input) {
    var view = el('input');
    view.type = 'range'; view.step = 1;
    view.min = Math.round(input.min / 2.54); view.max = Math.round(input.max / 2.54); view.value = Math.round(input.value / 2.54);
    ['aria-label', 'data-end'].forEach(function (a) {
      if (input.hasAttribute(a)) { view.setAttribute(a, input.getAttribute(a)); input.removeAttribute(a); }
    });
    if (input.id) { view.id = input.id; input.removeAttribute('id'); }
    input.parentNode.insertBefore(view, input);
    input.type = 'hidden';
    view.addEventListener('input', function () { input.value = Math.round(view.value * 2.54); });
    return view;
  }
  function say(out, main, sub) {
    out.textContent = main;
    if (sub) out.appendChild(el('small', '', sub));
  }
  function share(view) { return (view.value - view.min) / ((view.max - view.min) || 1); }

  // one thumb
  each('.slider', function (box) {
    var input = box.querySelector('input[type=range]'), out = box.querySelector('.readout'), track = box.querySelector('.track');
    var format = box.dataset.format, unit = box.dataset.unit, name = input.name, unset = box.hasAttribute('data-unset');
    var view = format === 'height' ? inches(input) : input;
    if (unset) input.removeAttribute('name');          // nothing is sent until they touch it
    function paint() {
      track.style.setProperty('--b', unset ? 0 : share(view));
      if (unset) return;
      if (format === 'height') say(out, feet(+view.value), T('%(n)s cm', { n: input.value }));
      else say(out, view.value + (unit ? ' ' + unit : ''));
    }
    function touch() {
      if (unset) { unset = false; box.removeAttribute('data-unset'); input.name = name; if (view !== input) input.value = Math.round(view.value * 2.54); }
      paint();
    }
    ['input', 'change', 'pointerdown', 'keydown'].forEach(function (ev) { view.addEventListener(ev, touch); });
    paint();
  });

  // two thumbs: from and to
  each('.pair', function (box) {
    var out = box.querySelector('.readout'), track = box.querySelector('.track'), format = box.dataset.format, pattern = box.dataset.say;
    var loStore = box.querySelector('input[data-end=lo]'), hiStore = box.querySelector('input[data-end=hi]');
    var lo = format === 'height' ? inches(loStore) : loStore, hi = format === 'height' ? inches(hiStore) : hiStore;
    function paint(moved) {
      if (+lo.value > +hi.value) { if (moved === hi) lo.value = hi.value; else hi.value = lo.value; }
      if (lo !== loStore) { loStore.value = Math.round(lo.value * 2.54); hiStore.value = Math.round(hi.value * 2.54); }
      track.style.setProperty('--a', share(lo));
      track.style.setProperty('--b', share(hi));
      lo.style.zIndex = share(lo) > 0.5 ? 3 : 2; hi.style.zIndex = share(lo) > 0.5 ? 2 : 3;
      if (format === 'height') say(out, T('%(lo)s to %(hi)s', { lo: feet(+lo.value), hi: feet(+hi.value) }), T('%(lo)s to %(hi)s cm', { lo: loStore.value, hi: hiStore.value }));
      else say(out, T(pattern || '%(lo)s to %(hi)s', { lo: lo.value, hi: hi.value }));   // the pattern arrives already in the reader's language
    }
    lo.addEventListener('input', function () { paint(lo); });
    hi.addEventListener('input', function () { paint(hi); });
    paint();
  });

  // date of birth: three short boxes that hand over to the next when full
  each('.dob', function (box) {
    var parts = [].slice.call(box.querySelectorAll('input'));
    parts.forEach(function (input, i) {
      input.addEventListener('input', function () {
        input.value = input.value.replace(/\D/g, '');
        if (input.value.length >= input.maxLength && parts[i + 1]) parts[i + 1].focus();
      });
      input.addEventListener('keydown', function (e) {
        if (e.key === 'Backspace' && !input.value && parts[i - 1]) parts[i - 1].focus();
      });
    });
  });

  // quick answers: tap to fill the box above
  each('.quick button[data-fill]', function (b) {
    var input = document.getElementById(b.dataset.fill);
    if (!input) return;
    b.addEventListener('click', function () {
      input.value = b.dataset.value;
      each('button[data-fill]', function (o) { o.setAttribute('aria-pressed', o === b ? 'true' : 'false'); }, b.parentNode);
      changed(input);
    });
    input.addEventListener('input', function () {
      b.setAttribute('aria-pressed', String(input.value) === b.dataset.value ? 'true' : 'false');
    });
    if (String(input.value) === b.dataset.value) b.setAttribute('aria-pressed', 'true');
  });

  // the best few matches for what has been typed, most likely first
  function matches(options, typed, skip) {
    var t = typed.trim().toLowerCase();
    var pool = options.filter(function (o) { return skip.indexOf(o.toLowerCase()) < 0; });
    if (!t) return [];
    var starts = pool.filter(function (o) { return o.toLowerCase().indexOf(t) === 0; });
    // a name that only has the letters somewhere inside it ("lud" in Haludbani) is offered when it starts a word
    // (New Delhi for "del"), or once enough has been typed for it to be meant
    var inside = pool.filter(function (o) {
      var at = o.toLowerCase().indexOf(t);
      return at > 0 && (t.length >= 4 || /[\s-]/.test(o.charAt(at - 1)));
    });
    return starts.concat(inside).slice(0, 6);
  }
  function chips(box, names, pick, show) {
    box.textContent = '';
    names.forEach(function (name) {
      var b = el('button', '', show ? show(name) : name);
      b.type = 'button';
      b.addEventListener('click', function () { pick(name); });
      box.appendChild(b);
    });
  }

  // a city: suggestions appear as chips while typing
  // a long list (every town in India) is fetched once, the first time a box that needs it is used
  var fetched = {};
  function longList(url, use) {
    if (!url || !window.fetch) return;
    fetched[url] = fetched[url] || fetch(url).then(function (r) { return r.ok ? r.json() : []; }).catch(function () { return []; });
    fetched[url].then(use);
  }

  each('input[data-suggest]', function (input) {
    var options = list(input.dataset.suggest), top = list(input.dataset.top), box = input.parentNode.querySelector('.suggest');
    if (!box) return;
    input.removeAttribute('list');
    function more() { longList(input.dataset.suggestUrl, function (names) { if (names.length) { options = names; draw(); } }); }
    input.addEventListener('focus', more, { once: true });
    if (input.value) more();
    function draw() {
      var typed = input.value.trim(), exact = options.some(function (o) { return o.toLowerCase() === typed.toLowerCase(); });
      chips(box, typed ? (exact ? [] : matches(options, typed, [])) : top, function (name) { input.value = name; draw(); changed(input); });
    }
    input.addEventListener('input', draw);
    draw();
  });

  // several short answers (cities, languages): chips with a box to add another
  each('.tags', function (box) {
    var store = box.querySelector('input'), options = list(box.dataset.options), top = list(box.dataset.top);
    // what is kept is the English name; `labels` is how the reader sees it ("Hindi" shown as "हिन्दी"), `stored` the way back
    var labels = {}, stored = {};
    try { labels = JSON.parse(box.dataset.labels || '{}'); } catch (e) { labels = {}; }
    Object.keys(labels).forEach(function (k) { stored[labels[k].toLowerCase()] = k; });
    function show(name) { return labels[name] || name; }
    var wanted = false;
    function more() { if (wanted) return; wanted = true; longList(box.dataset.optionsUrl, function (names) { if (names.length) { options = names; draw(); } }); }
    var items = store.value.split(',').map(function (s) { return s.trim(); }).filter(Boolean);
    var row = el('div', 'tagrow'), add = el('input'), sug = el('div', 'quick suggest');
    add.type = 'text'; add.placeholder = store.placeholder || T('Type to add'); add.autocomplete = 'off';
    add.id = store.id + '-add';
    var label = document.querySelector('label[for="' + store.id + '"]');
    if (label) label.htmlFor = add.id;
    store.type = 'hidden';
    sug.setAttribute('role', 'group'); sug.setAttribute('aria-label', T('Tap to add'));
    [row, add, sug].forEach(function (n) { box.appendChild(n); });
    function taken() { return items.map(function (s) { return s.toLowerCase(); }); }
    function draw() {
      store.value = items.join(', ');
      row.textContent = '';
      items.forEach(function (name) {
        var chip = el('span', 'tagchip', show(name)), x = el('button', '', '×');
        x.type = 'button'; x.setAttribute('aria-label', T('Remove %(name)s', { name: show(name) }));
        x.addEventListener('click', function () { items.splice(items.indexOf(name), 1); draw(); add.focus(); });
        chip.appendChild(x); row.appendChild(chip);
      });
      var typed = add.value.trim();
      var names = typed ? matches(options, typed, taken()) : top.filter(function (o) { return taken().indexOf(o.toLowerCase()) < 0; });
      if (typed) {                                       // typed in their own script: match what they see as well
        var low = typed.toLowerCase();
        options.forEach(function (o) {
          if (names.indexOf(o) < 0 && taken().indexOf(o.toLowerCase()) < 0 && show(o).toLowerCase().indexOf(low) === 0) names.unshift(o);
        });
      }
      chips(sug, names, push, show);
    }
    function push(name) {
      name = (name || '').trim().replace(/,+$/, '');
      name = stored[name.toLowerCase()] || name;
      if (name && taken().indexOf(name.toLowerCase()) < 0) items.push(name);
      add.value = '';
      draw();
    }
    add.addEventListener('focus', more);
    add.addEventListener('input', function () { more(); if (/,$/.test(add.value)) push(add.value); else draw(); });
    add.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && add.value.trim()) { e.preventDefault(); push(add.value); }
      if (e.key === 'Backspace' && !add.value && items.length) { items.pop(); draw(); }
    });
    var form = box.closest('form');
    if (form) form.addEventListener('submit', function () { if (add.value.trim()) push(add.value); });
    draw();
  });

  // the dashboard menu folds away on a phone, leaving the page you are on and a Menu button
  each('.side .menu-btn', function (btn) {
    var side = btn.closest('.side');
    btn.hidden = false;
    side.classList.add('fold');
    btn.addEventListener('click', function () {
      var open = side.classList.toggle('open');
      btn.setAttribute('aria-expanded', open ? 'true' : 'false');
      btn.textContent = open ? T('Close') : T('Menu');
    });
  });

  // a button that copies its words: <button data-copy="...">; the label says so for a moment
  function copyOldWay(text) {
    return new Promise(function (done, fail) {
      var box = el('textarea'); box.value = text; box.setAttribute('readonly', ''); box.style.position = 'fixed'; box.style.opacity = '0';
      document.body.appendChild(box); box.select();
      try { document.execCommand('copy') ? done() : fail(); } catch (e) { fail(e); }
      document.body.removeChild(box);
    });
  }
  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text).catch(function () { return copyOldWay(text); });
    return copyOldWay(text);
  }
  document.addEventListener('click', function (e) {
    var b = e.target.closest ? e.target.closest('[data-copy]') : null;
    if (b) {
      var was = b.dataset.was || b.textContent;
      b.dataset.was = was;
      copyText(b.dataset.copy).then(function () {
        b.textContent = T('Copied');
        setTimeout(function () { b.textContent = was; }, 1600);
      }, function () { b.textContent = T('Press and hold the text to copy'); });
    }
    if (e.target.closest && e.target.closest('[data-print]')) window.print();
  });

  // a field that only matters for one answer to another question
  each('[data-show-when]', function (wrap) {
    var rule = wrap.dataset.showWhen.split('='), form = wrap.closest('form') || document;
    function sync() {
      var on = form.querySelector('input[name="' + rule[0] + '"]:checked');
      wrap.hidden = !(on && on.value === rule[1]);
    }
    form.addEventListener('input', sync);
    form.addEventListener('change', sync);
    sync();
  });
})();
