// The public map: anonymous singles (round pins) and wedding services (diamonds).
// regions.js draws the visitor's circles on the same map, so the map and the pins are shared.
(function () {
  var el = document.getElementById('vowmap');
  if (!el || !window.L) return;
  var base = el.dataset.base || '';
  var map = window.vowMap = L.map(el, { scrollWheelZoom: false, minZoom: 4, maxZoom: 12 }).setView([23.4, 79.4], 5);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 12, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
  }).addTo(map);
  // singles in one city overlap at most zooms, so they are drawn as one disc with a count until you zoom in
  var singles = L.markerClusterGroup ? L.markerClusterGroup({
    showCoverageOnHover: false, maxClusterRadius: 34, spiderfyDistanceMultiplier: 1.6,
    iconCreateFunction: function (c) {
      return L.divIcon({ className: 'pinwrap', html: '<span class="pin-many">' + c.getChildCount() + '</span>', iconSize: [40, 40], iconAnchor: [20, 20] });
    }
  }) : L.layerGroup();
  var layers = { single: singles.addTo(map), service: L.layerGroup().addTo(map) };

  function icon(kind) {
    // the shape sits on an inner element because Leaflet positions the outer one with its own transform
    return L.divIcon({ className: 'pinwrap', html: '<span class="pin pin-' + kind + '"></span>',
      iconSize: [22, 22], iconAnchor: [11, 11], popupAnchor: [0, -10] });
  }
  function node(tag, text, attrs) {
    var n = document.createElement(tag);
    if (text) n.textContent = text;
    for (var k in (attrs || {})) n.setAttribute(k, attrs[k]);
    return n;
  }
  function rupees(n) { return '₹' + Number(n).toLocaleString('en-IN'); }
  function popup(p) {
    var box = node('div');
    if (p.t === 'single') {
      box.appendChild(node('b', p.who + ', ' + p.age));
      box.appendChild(node('div', p.field ? T('%(work)s, near %(area)s', { work: T(p.field), area: p.area }) : T('Near %(area)s', { area: p.area })));
      box.appendChild(node('div', p.verified ? T('Income verified') : T('Income not yet verified')));
      if (p.demo) box.appendChild(node('div', T('Sample dot, not a real person')));
      box.appendChild(node('a', T('Ask to be introduced'), { class: 'btn small', href: base + '/intro/' + p.code }));
    } else {
      box.appendChild(node('b', p.name));
      box.appendChild(node('div', p.kind + ', ' + p.area));
      if (p.from) box.appendChild(node('div', T('From %(price)s', { price: rupees(p.from) })));
      if (p.demo) box.appendChild(node('div', T('Sample listing')));
      box.appendChild(node('a', T('Ask about this'), { class: 'btn small', href: base + '/services?vendor=' + p.id + '#enquire' }));
    }
    return box;
  }

  fetch('/api/pins').then(function (r) { return r.json(); }).then(function (d) {
    d.pins.forEach(function (p) {
      var title = p.t === 'single' ? p.who + ', ' + p.age + ', near ' + p.area : p.name + ', ' + p.kind;
      layers[p.t].addLayer(L.marker([p.lat, p.lng], { icon: icon(p.t), title: title, alt: title }).bindPopup(popup(p)));
    });
    var count = document.getElementById('pincount');
    if (count) count.textContent = T('%(n)s people on the map', { n: d.pins.length });
    window.vowPins = d.pins;
    document.dispatchEvent(new Event('vow:pins'));
  });

  document.querySelectorAll('[data-layer]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var on = btn.getAttribute('aria-pressed') !== 'true';
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
      if (on) map.addLayer(layers[btn.dataset.layer]); else map.removeLayer(layers[btn.dataset.layer]);
    });
  });
})();
