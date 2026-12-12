// Coordination map: heat layer and pins of the reports, a list of what is in view,
// and quick status changes. Refreshes every minute.
(function () {
  var settings = JSON.parse(document.getElementById('map-settings').textContent);
  var page = JSON.parse(document.getElementById('page-settings').textContent);
  var csrf = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || '';
  var REFRESH_MS = 60000;
  var STATUS_COLORS = {
    new: '#f14668', verified: '#ff8a00', assigned: '#3e8ed0', in_progress: '#7957d5',
    resolved: '#48c78e', duplicate: '#b5b5b5', rejected: '#b5b5b5'
  };
  var statusLabels = Object.fromEntries(page.statuses);
  var kindLabels = Object.fromEntries(page.kinds);
  var priorityLabels = Object.fromEntries(page.priorities);

  var map = L.map('incident-map').setView(settings.center, settings.zoom);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    maxZoom: 19
  }).addTo(map);

  var heat = L.heatLayer([], { radius: 28, blur: 22, maxZoom: 16, minOpacity: 0.35 });
  var pins = L.markerClusterGroup({ maxClusterRadius: 40 });
  var markers = {};
  var features = [];
  var layerMode = null; // null = automatic by zoom
  var openOnLoad = (location.hash.match(/^#denuncia-(\d+)$/) || [])[1];

  // ---- Filters, kept in the URL so a view can be shared ----
  var filters = document.getElementById('filters');

  function readUrl() {
    var params = new URLSearchParams(location.search);
    (params.get('kinds') || '').split(',').forEach(function (kind) {
      var box = filters.querySelector('input[name=kinds][value="' + kind + '"]');
      if (box) box.checked = true;
    });
    ['status', 'since', 'priority'].forEach(function (name) {
      if (params.get(name) !== null) filters.elements[name].value = params.get(name);
    });
    if (params.get('ver')) layerMode = params.get('ver');
  }

  function query() {
    var params = new URLSearchParams();
    var kinds = Array.prototype.filter.call(filters.querySelectorAll('input[name=kinds]'), function (b) { return b.checked; })
      .map(function (b) { return b.value; });
    if (kinds.length) params.set('kinds', kinds.join(','));
    params.set('status', filters.elements.status.value);
    params.set('since', filters.elements.since.value);
    if (filters.elements.priority.value) params.set('priority', filters.elements.priority.value);
    return params;
  }

  function writeUrl() {
    var params = query();
    if (layerMode) params.set('ver', layerMode);
    // Only the hash this page uses (#denuncia-N) is carried over.
    var hash = /^#denuncia-\d+$/.test(location.hash) ? location.hash : '';
    history.replaceState(null, '', '?' + params.toString() + hash);
    document.getElementById('export-link').href = page.exportUrl + '?' + query().toString();
  }

  // ---- Layers ----
  function glyph(kinds) {
    var danger = kinds.indexOf('wires') !== -1 || kinds.indexOf('pole') !== -1;
    var tree = kinds.indexOf('tree') !== -1;
    return (tree ? '🌳' : '') + (danger ? '⚡' : '');
  }

  function icon(p) {
    return L.divIcon({
      className: '',
      html: '<div class="incident-pin" style="background:' + (STATUS_COLORS[p.status] || '#888') +
        ';width:' + (p.kinds.length > 1 ? 40 : 28) + 'px;height:28px;border-radius:14px">' + glyph(p.kinds) + '</div>',
      iconSize: [p.kinds.length > 1 ? 40 : 28, 28],
      iconAnchor: [14, 14]
    });
  }

  function showLayers() {
    var mode = layerMode || (map.getZoom() >= 15 ? 'pins' : 'heat');
    if (mode === 'heat') { map.removeLayer(pins); map.addLayer(heat); } else { map.removeLayer(heat); map.addLayer(pins); }
    filters.querySelectorAll('[data-layer]').forEach(function (b) {
      b.classList.toggle('is-info', b.dataset.layer === mode);
    });
  }

  function render(data) {
    features = data.features;
    heat.setLatLngs(features.map(function (f) {
      return [f.geometry.coordinates[1], f.geometry.coordinates[0], f.properties.weight];
    }));
    pins.clearLayers();
    markers = {};
    features.forEach(function (f) {
      var p = f.properties;
      var marker = L.marker([f.geometry.coordinates[1], f.geometry.coordinates[0]], { icon: icon(p), title: '#' + p.pk });
      marker.on('click', function () { openPopup(p.pk); });
      markers[p.pk] = marker;
      pins.addLayer(marker);
    });
    var summary = data.summary || {};
    var counts = Object.assign({ open: summary.open, new_last_hour: summary.new_last_hour, resolved_today: summary.resolved_today }, summary.open_by_kind || {});
    document.querySelectorAll('[data-count]').forEach(function (el) {
      var value = counts[el.dataset.count];
      el.textContent = value === undefined ? '–' : value;
    });
    renderList();
    if (openOnLoad && markers[openOnLoad]) { openPopup(openOnLoad, true); openOnLoad = null; }
  }

  function load() {
    fetch(page.geoUrl + '?' + query().toString(), { credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(render)
      .catch(function () {});
  }

  // ---- List of what is in view ----
  var list = document.getElementById('incident-list');

  function el(tag, text, className) {
    var node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function age(iso) {
    var minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
    if (minutes < 60) return 'hace ' + minutes + ' min';
    if (minutes < 48 * 60) return 'hace ' + Math.round(minutes / 60) + ' h';
    return 'hace ' + Math.round(minutes / 1440) + ' días';
  }

  function renderList() {
    var bounds = map.getBounds();
    var visible = features.filter(function (f) {
      return bounds.contains([f.geometry.coordinates[1], f.geometry.coordinates[0]]);
    });
    list.innerHTML = '';
    if (!visible.length) { list.appendChild(el('p', 'No hay denuncias en esta zona con estos filtros.', 'has-text-grey is-size-7')); return; }
    visible.forEach(function (f) {
      var p = f.properties;
      var item = el('div', undefined, 'incident-item');
      item.id = 'item-' + p.pk;
      var title = el('p');
      title.appendChild(el('strong', '#' + p.pk + ' ' + p.kinds.map(function (k) { return kindLabels[k]; }).join(', ')));
      var tag = el('span', statusLabels[p.status], 'tag is-small ml-2');
      tag.style.background = STATUS_COLORS[p.status];
      tag.style.color = '#fff';
      title.appendChild(document.createTextNode(' '));
      title.appendChild(tag);
      item.appendChild(title);
      item.appendChild(el('p', [p.address, priorityLabels[p.priority], age(p.reported_at)].filter(Boolean).join(' · '), 'is-size-7'));
      item.addEventListener('click', function () { openPopup(p.pk, true); });
      list.appendChild(item);
    });
  }

  // ---- Popup with the details and status buttons ----
  function openPopup(pk, centre) {
    var marker = markers[pk];
    if (!marker) return;
    if (centre) map.setView(marker.getLatLng(), Math.max(map.getZoom(), 16));
    document.querySelectorAll('.incident-item.is-active').forEach(function (n) { n.classList.remove('is-active'); });
    var item = document.getElementById('item-' + pk);
    if (item) item.classList.add('is-active');
    var popup = L.popup({ maxWidth: 260 }).setLatLng(marker.getLatLng()).setContent('Cargando…').openOn(map);
    fetch(page.detailUrl.replace(/0$/, pk), { credentials: 'same-origin' })
      .then(function (r) { return r.json(); })
      .then(function (d) { popup.setContent(popupContent(d)); });
  }

  function popupContent(d) {
    var box = el('div', undefined, 'incident-popup');
    var photo = d.photos.find(function (p) { return p.kind === 'report'; }) || d.photos[0];
    if (photo) {
      var link = el('a');
      link.href = photo.url;
      link.target = '_blank';
      var img = el('img');
      img.src = photo.thumb;
      img.alt = 'Foto de la denuncia';
      link.appendChild(img);
      box.appendChild(link);
    }
    box.appendChild(el('strong', '#' + d.id + ' · ' + d.kinds_display));
    box.appendChild(el('p', d.status_display + ' · ' + d.priority_display + ' · ' + age(d.reported_at), 'is-size-7'));
    if (d.address) box.appendChild(el('p', d.address));
    if (d.description) box.appendChild(el('p', d.description, 'is-size-7'));
    if (d.reporter_name || d.reporter_phone) {
      box.appendChild(el('p', 'Vecino: ' + [d.reporter_name, d.reporter_phone].filter(Boolean).join(' · '), 'is-size-7'));
    }
    var directions = el('a', 'Cómo llegar', 'is-size-7');
    directions.href = 'https://www.google.com/maps/dir/?api=1&destination=' + d.lat + ',' + d.lng;
    directions.target = '_blank';
    box.appendChild(directions);
    if (page.canChange) {
      var field = el('div', undefined, 'select is-small mt-2');
      var select = el('select');
      select.setAttribute('aria-label', 'Cambiar estado');
      page.statuses.forEach(function (s) {
        var option = el('option', s[1]);
        option.value = s[0];
        option.selected = s[0] === d.status;
        select.appendChild(option);
      });
      select.addEventListener('change', function () { changeStatus(d.id, select.value, field); });
      field.appendChild(select);
      box.appendChild(el('br'));
      box.appendChild(field);
    }
    return box;
  }

  function changeStatus(pk, status, field) {
    field.classList.add('is-loading');
    var body = new FormData();
    body.append('status', status);
    fetch(page.statusUrl.replace(/0\/estado$/, pk + '/estado'), {
      method: 'POST', body: body, credentials: 'same-origin', headers: { 'X-CSRFToken': csrf }
    })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function () { map.closePopup(); load(); })
      .catch(function () { field.classList.remove('is-loading'); field.classList.add('is-danger'); });
  }

  // ---- Wiring ----
  readUrl();
  writeUrl();
  showLayers();
  filters.addEventListener('change', function () { writeUrl(); load(); });
  filters.querySelectorAll('[data-layer]').forEach(function (b) {
    b.addEventListener('click', function () {
      layerMode = layerMode === b.dataset.layer ? null : b.dataset.layer;
      writeUrl();
      showLayers();
    });
  });
  map.on('zoomend', showLayers);
  map.on('moveend', renderList);
  load();
  setInterval(load, REFRESH_MS);
})();
