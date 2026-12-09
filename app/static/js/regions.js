// Up to three circles on a map: tap to add one, slide to set how far around it.
// On the joining step the circles are saved to the profile. On the home page they count the
// pins inside and are carried into joining.
(function () {
  var box = document.getElementById('regions');
  if (!box || !window.L) return;
  var MAX = +box.dataset.max || 3, START_KM = 30, COLOURS = ['#142F34', '#C7623F', '#3F8790'];
  var list = document.getElementById('region_list'), note = document.getElementById('region_note'),
      value = document.getElementById('region_value'), cityInput = document.getElementById('region_city'),
      addBtn = document.getElementById('region_add'), toggle = document.getElementById('region_toggle'),
      go = document.getElementById('region_go'), count = document.getElementById('region_count');
  var cities = [];
  try { cities = JSON.parse(document.getElementById('city_points').textContent); } catch (e) { cities = []; }

  var map = window.vowMap, drawing = !toggle;
  if (!map) {
    var el = document.getElementById('regionmap');
    if (!el) return;
    map = L.map(el, { scrollWheelZoom: false, minZoom: 4, maxZoom: 12 }).setView([23.4, 79.4], 4);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 12, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    }).addTo(map);
    var lat0 = parseFloat(el.dataset.lat), lng0 = parseFloat(el.dataset.lng);
    if (!isNaN(lat0) && !isNaN(lng0)) map.setView([lat0, lng0], 7);
  }
  var items = [];   // {lat, lng, km, colour, circle}

  function distance(aLat, aLng, bLat, bLng) {
    var rad = Math.PI / 180, dLat = (bLat - aLat) * rad, dLng = (bLng - aLng) * rad;
    var a = Math.pow(Math.sin(dLat / 2), 2) + Math.cos(aLat * rad) * Math.cos(bLat * rad) * Math.pow(Math.sin(dLng / 2), 2);
    return 6371 * 2 * Math.asin(Math.sqrt(a));
  }
  function place(lat, lng) {
    var best = null, far = 1e9;
    cities.forEach(function (c) { var d = distance(lat, lng, c[1], c[2]); if (d < far) { far = d; best = c[0]; } });
    return best ? (far <= 12 ? best : T('a spot %(km)s km from %(city)s', { km: Math.round(far), city: best })) : T('this spot');
  }
  function say(text) { if (note) note.textContent = text; }
  function save() {
    value.value = JSON.stringify(items.map(function (r) { return { lat: +r.lat.toFixed(3), lng: +r.lng.toFixed(3), km: r.km }; }));
    if (go) go.hidden = !items.length;
    if (count) {
      var pins = (window.vowPins || []).filter(function (p) { return p.t === 'single'; });
      var inside = pins.filter(function (p) {
        return items.some(function (r) { return distance(r.lat, r.lng, p.lat, p.lng) <= r.km; });
      }).length;
      count.textContent = inside ? T(inside === 1 ? '%(n)s person on the map inside what you drew' : '%(n)s people on the map inside what you drew', { n: inside })
        : T('Nobody on the map inside what you drew yet. Be the first there.');
    }
  }
  function draw() {
    list.textContent = '';
    items.forEach(function (r, i) {
      var li = document.createElement('li'), dot = document.createElement('span'), where = document.createElement('span'),
          slide = document.createElement('input'), out = document.createElement('output'), x = document.createElement('button');
      dot.className = 'swatch'; dot.style.background = r.colour;
      where.className = 'where'; where.textContent = T('Around %(place)s', { place: place(r.lat, r.lng) });
      slide.type = 'range'; slide.min = 5; slide.max = 300; slide.step = 5; slide.value = r.km;
      slide.setAttribute('aria-label', T('How far around %(place)s, in kilometres', { place: place(r.lat, r.lng) }));
      out.textContent = r.km + ' km';
      slide.addEventListener('input', function () {
        r.km = +slide.value; r.circle.setRadius(r.km * 1000); out.textContent = r.km + ' km'; save();
      });
      x.type = 'button'; x.className = 'x'; x.textContent = T('Remove');
      x.setAttribute('aria-label', T('Remove the circle around %(place)s', { place: place(r.lat, r.lng) }));
      x.addEventListener('click', function () { map.removeLayer(r.circle); items.splice(items.indexOf(r), 1); draw(); });
      [dot, where, slide, out, x].forEach(function (n) { li.appendChild(n); });
      list.appendChild(li);
    });
    save();
    if (items.length >= MAX) say(T('That is all %(n)s. Remove one to move it.', { n: MAX }));
    else if (items.length) say(T('%(n)s more if you want.', { n: MAX - items.length }));
  }
  function add(lat, lng, km) {
    if (items.length >= MAX) { say(T('That is all %(n)s. Remove one to move it.', { n: MAX })); return; }
    if (lat < 6 || lat > 37.5 || lng < 68 || lng > 97.5) { say(T('Tap inside India.')); return; }
    var colour = COLOURS.filter(function (c) { return !items.some(function (r) { return r.colour === c; }); })[0] || COLOURS[0];
    var circle = L.circle([lat, lng], { radius: km * 1000, color: colour, weight: 2, fillColor: colour, fillOpacity: 0.18,
      interactive: false }).addTo(map);
    items.push({ lat: lat, lng: lng, km: km, colour: colour, circle: circle });
    draw();
  }

  map.on('click', function (e) { if (drawing) add(e.latlng.lat, e.latlng.lng, START_KM); });
  if (toggle) toggle.addEventListener('click', function () {
    drawing = !drawing;
    toggle.setAttribute('aria-pressed', drawing ? 'true' : 'false');
    map.getContainer().classList.toggle('drawing', drawing);
    if (!items.length) say(drawing ? T('Tap the map to draw a circle.') : T('Switch this on, then tap the map.'));
  });
  function addCity() {
    var name = (cityInput.value || '').trim().toLowerCase();
    var hit = cities.filter(function (c) { return c[0].toLowerCase() === name; })[0];
    if (!hit) { say(T('We do not have that city yet. Tap the map instead.')); return; }
    add(hit[1], hit[2], START_KM);
    map.setView([hit[1], hit[2]], 8);
    cityInput.value = '';
  }
  if (addBtn && cityInput) {
    addBtn.addEventListener('click', addCity);
    cityInput.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); addCity(); } });
  }
  document.addEventListener('vow:pins', save);

  var first = [];
  try { first = JSON.parse(value.value || '[]'); } catch (e) { first = []; }
  first.slice(0, MAX).forEach(function (r) { add(+r.lat, +r.lng, +r.km || START_KM); });
  if (items.length) map.fitBounds(L.featureGroup(items.map(function (r) { return r.circle; })).getBounds().pad(0.15));
  else if (!toggle) say(T('Tap the map, or type a city.'));
})();
