// A member's own map: only people who fit them, as pins. Tapping a pin shows what a stranger may know;
// "Open profile" posts to the server, which shows the full card and counts it against their allowance.
// regions.js draws their circles on the same map (window.vowMap) and counts the pins inside (window.vowPins).
(function () {
  var el = document.getElementById('vowmap');
  if (!el || !window.L) return;
  var here = el.dataset.here, left = +el.dataset.left, unlimited = el.dataset.unlimited === '1', plans = el.dataset.plans === '1';
  var pins = [];
  try { pins = JSON.parse(document.getElementById('member_pins').textContent); } catch (e) { pins = []; }

  var map = window.vowMap = L.map(el, { scrollWheelZoom: false, minZoom: 4, maxZoom: 12 }).setView([23.4, 79.4], 5);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 12, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
  }).addTo(map);

  var CLASS = { 'new': '', far: ' pin-far', open: ' pin-open', interested: ' pin-interested' };
  function icon(state) {
    // the shape sits on an inner element because Leaflet positions the outer one with its own transform
    return L.divIcon({ className: 'pinwrap', html: '<span class="pin' + (CLASS[state] || '') + '"></span>',
      iconSize: [22, 22], iconAnchor: [11, 11], popupAnchor: [0, -10] });
  }
  function node(tag, text, attrs) {
    var n = document.createElement(tag);
    if (text) n.textContent = text;
    for (var k in (attrs || {})) n.setAttribute(k, attrs[k]);
    return n;
  }
  function popup(p) {
    var box = node('div');
    box.appendChild(node('b', p.who + ', ' + p.age));
    box.appendChild(node('div', p.field ? T('%(work)s, near %(area)s', { work: T(p.field), area: p.area }) : T('Near %(area)s', { area: p.area })));
    box.appendChild(node('div', p.verified ? T('Income verified') : T('Income not yet verified')));
    if (p.state === 'far') box.appendChild(node('div', T('Outside the areas you drew')));
    if (p.pick) {
      box.appendChild(node('div', p.state === 'interested' ? T('You said yes') : T('You opened this one')));
      box.appendChild(node('a', T('See profile'), { 'class': 'btn small', href: here + '/profile/' + p.pick }));
    } else if (unlimited || left > 0) {
      var form = node('form', '', { method: 'post', action: here + '/open/' + p.code });
      form.appendChild(node('button', T('Open profile'), { 'class': 'btn small', type: 'submit' }));
      box.appendChild(form);
      if (!unlimited) box.appendChild(node('small', T('Uses 1 of the %(left)s you have left', { left: left })));
    } else {
      box.appendChild(node('div', T('You have opened everyone you can for now.')));
      box.appendChild(node('a', plans ? T('See plans') : T('Invite a friend'), { 'class': 'btn small', href: here + (plans ? '/upgrade' : '/invite') }));
    }
    return box;
  }

  // people in one city sit within a kilometre or two of each other, so pins that would overlap are drawn as
  // one disc with a count; tapping it zooms in, and at full zoom fans the pins out
  var group = L.markerClusterGroup ? L.markerClusterGroup({
    showCoverageOnHover: false, maxClusterRadius: 34, spiderfyDistanceMultiplier: 1.6,
    iconCreateFunction: function (c) {
      var fresh = c.getAllChildMarkers().some(function (m) { return m.options.state === 'new'; });
      return L.divIcon({ className: 'pinwrap', html: '<span class="pin-many' + (fresh ? '' : ' seen') + '">' + c.getChildCount() + '</span>',
        iconSize: [40, 40], iconAnchor: [20, 20] });
    }
  }) : L.layerGroup();
  var order = { far: 0, pass: 0, open: 1, interested: 2, 'new': 3 }, fresh = [], all = [];
  pins.forEach(function (p) {
    if (p.state === 'pass') return;                         // people they passed on stay off their map
    var title = p.who + ', ' + p.age + ', near ' + p.area;
    group.addLayer(L.marker([p.lat, p.lng], { icon: icon(p.state), title: title, alt: title, state: p.state,
      zIndexOffset: (order[p.state] || 0) * 1000 }).bindPopup(popup(p)));
    (p.state === 'new' ? fresh : all).push([p.lat, p.lng]);
  });
  map.addLayer(group);
  var lat0 = parseFloat(el.dataset.lat), lng0 = parseFloat(el.dataset.lng), focus = fresh.length ? fresh : all;
  if (focus.length) map.fitBounds(L.latLngBounds(focus).pad(0.3), { maxZoom: 10 });     // open on the people still to see
  else if (!isNaN(lat0) && !isNaN(lng0)) map.setView([lat0, lng0], 7);

  // regions.js counts the people still to open inside the circles being drawn
  window.vowPins = pins.filter(function (p) { return p.state === 'new' || p.state === 'far'; })
    .map(function (p) { return { t: 'single', lat: p.lat, lng: p.lng }; });
  document.dispatchEvent(new Event('vow:pins'));
})();
