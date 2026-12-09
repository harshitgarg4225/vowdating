// Profile form: tap the map to drop an approximate pin. The server rounds it to about 1 km.
(function () {
  var el = document.getElementById('pinmap');
  if (!el || !window.L) return;
  var lat = document.getElementById('pin_lat'), lng = document.getElementById('pin_lng'), note = document.getElementById('pin_note');
  var map = L.map(el, { scrollWheelZoom: false, minZoom: 4, maxZoom: 12 }).setView([23.4, 79.4], 4);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 12, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
  }).addTo(map);
  var marker = null;
  function place(ll) {
    if (marker) marker.setLatLng(ll); else marker = L.marker(ll, {
      icon: L.divIcon({ className: 'pinwrap', html: '<span class="pin"></span>', iconSize: [22, 22], iconAnchor: [11, 11] }),
      alt: T('Roughly where you are')
    }).addTo(map);
    lat.value = ll.lat.toFixed(4); lng.value = ll.lng.toFixed(4);
    if (note) note.textContent = T('Marked. We will round it before anyone sees it.');
  }
  map.on('click', function (e) { place(e.latlng); });
  if (lat.value && lng.value) { place(L.latLng(parseFloat(lat.value), parseFloat(lng.value))); map.setView(marker.getLatLng(), 9); }
})();
