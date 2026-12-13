// Form to load a fallen tree, wire or pole report pasted from WhatsApp Web.
(function () {
  var config = window.INCIDENT_FORM;
  var settings = JSON.parse(document.getElementById('map-settings').textContent);
  var form = document.getElementById('incident-form');
  var csrf = form.querySelector('[name=csrfmiddlewaretoken]').value;
  var latInput = document.getElementById('id_latitude');
  var lngInput = document.getElementById('id_longitude');
  var statusLine = document.getElementById('parse-status');
  var MAX_SIDE = 1600;
  var MAX_PHOTOS = 6;

  // ---- Map and marker ----
  var map = L.map('incident-map').setView(settings.center, settings.zoom);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    maxZoom: 19
  }).addTo(map);
  var marker = null;

  function setLocation(lat, lng, options) {
    options = options || {};
    latInput.value = lat.toFixed(6);
    lngInput.value = lng.toFixed(6);
    if (!marker) {
      marker = L.marker([lat, lng], { draggable: true, title: 'Ubicación de la denuncia' }).addTo(map);
      marker.on('dragend', function (e) {
        var p = e.target.getLatLng();
        setLocation(p.lat, p.lng, { keepView: true });
      });
    } else {
      marker.setLatLng([lat, lng]);
    }
    if (!options.keepView) {
      map.setView([lat, lng], Math.max(map.getZoom(), 16));
    }
    checkDuplicates(lat, lng);
    fillAddress(lat, lng);
  }

  map.on('click', function (e) { setLocation(e.latlng.lat, e.latlng.lng, { keepView: true }); });
  if (latInput.value && lngInput.value) {
    setLocation(parseFloat(latInput.value), parseFloat(lngInput.value));
  }

  // Same reverse geocoder as /solicitar, only to suggest an address when there is none.
  function fillAddress(lat, lng) {
    var address = document.getElementById('id_address');
    if (address.value.trim()) return;
    fetch('https://geo.cabu.dev/v1/geoinversa/' + lat + '/' + lng)
      .then(function (r) { return r.json(); })
      .then(function (data) {
        var d = data.data || {};
        if (address.value.trim()) return;
        address.value = [d.direccion, d.localidad, d.distrito].filter(Boolean).join(', ');
      })
      .catch(function () {});
  }

  // ---- Duplicates nearby ----
  var duplicatesBox = document.getElementById('duplicates');
  var duplicateList = document.getElementById('duplicate-list');

  function text(tag, value, className) {
    var el = document.createElement(tag);
    el.textContent = value;
    if (className) el.className = className;
    return el;
  }

  function checkDuplicates(lat, lng) {
    fetch(config.duplicatesUrl + '?lat=' + lat + '&lng=' + lng, { credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : { duplicates: [] }; })
      .then(function (data) {
        duplicateList.innerHTML = '';
        data.duplicates.forEach(function (d) {
          var row = document.createElement('div');
          row.className = 'duplicate box';
          if (d.thumb) {
            var img = document.createElement('img');
            img.src = d.thumb;
            img.alt = '';
            row.appendChild(img);
          }
          var info = document.createElement('div');
          info.style.flex = '1';
          info.appendChild(text('strong', '#' + d.id + ' · ' + d.kinds));
          info.appendChild(text('p', [d.address, d.distance_m + ' m', d.reported_at, d.status].filter(Boolean).join(' · '), 'is-size-7'));
          if (d.description) info.appendChild(text('p', d.description, 'is-size-7'));
          row.appendChild(info);
          var button = text('button', 'Es la misma', 'button is-warning is-small');
          button.type = 'submit';
          button.setAttribute('formaction', d.merge_url);
          button.setAttribute('formnovalidate', '');
          row.appendChild(button);
          duplicateList.appendChild(row);
        });
        duplicatesBox.classList.toggle('is-hidden', data.duplicates.length === 0);
      })
      .catch(function () {});
  }

  // ---- Parse the pasted message ----
  var rawText = document.getElementById('id_raw_text');
  var parseTimer = null;

  function fillIfEmpty(id, value) {
    var el = document.getElementById(id);
    if (el && value && !el.value.trim()) el.value = value;
  }

  function applyParsed(result) {
    if (result.lat !== null && result.lng !== null) setLocation(result.lat, result.lng);
    fillIfEmpty('id_reporter_name', result.reporter_name);
    fillIfEmpty('id_reporter_phone', result.reporter_phone);
    fillIfEmpty('id_reported_at', result.reported_at);
    fillIfEmpty('id_description', result.description);
    result.kinds.forEach(function (kind) {
      var box = form.querySelector('input[name=kinds][value="' + kind + '"]');
      if (box) box.checked = true;
    });
    var priority = document.getElementById('id_priority');
    if (result.priority && priority.value === 'other') priority.value = result.priority;
    statusLine.textContent = result.warnings.join(' ');
  }

  function parse() {
    if (!rawText.value.trim()) return;
    statusLine.textContent = 'Leyendo el mensaje…';
    var body = new FormData();
    body.append('text', rawText.value);
    fetch(config.parseUrl, { method: 'POST', body: body, credentials: 'same-origin', headers: { 'X-CSRFToken': csrf } })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(applyParsed)
      .catch(function () { statusLine.textContent = 'No pude leer el mensaje. Completá los datos a mano.'; });
  }

  rawText.addEventListener('input', function () {
    clearTimeout(parseTimer);
    parseTimer = setTimeout(parse, 500);
  });

  // ---- Photos: drop, paste or pick; shrunk before upload ----
  var fileInput = document.getElementById('id_photos');
  var dropZone = document.getElementById('drop-zone');
  var photoList = document.getElementById('photo-list');
  var photos = [];

  function syncInput() {
    var transfer = new DataTransfer();
    photos.forEach(function (file) { transfer.items.add(file); });
    fileInput.files = transfer.files;
    photoList.innerHTML = '';
    photos.forEach(function (file, index) {
      var figure = document.createElement('figure');
      var img = document.createElement('img');
      img.src = URL.createObjectURL(file);
      img.alt = 'Foto ' + (index + 1);
      var remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'delete is-small';
      remove.setAttribute('aria-label', 'Quitar foto');
      remove.addEventListener('click', function () { photos.splice(index, 1); syncInput(); });
      figure.appendChild(img);
      figure.appendChild(remove);
      photoList.appendChild(figure);
    });
  }

  function shrink(file) {
    return new Promise(function (resolve) {
      var img = new Image();
      img.onload = function () {
        var scale = Math.min(1, MAX_SIDE / Math.max(img.width, img.height));
        if (scale === 1 && file.size < 1024 * 1024) { resolve(file); return; }
        var canvas = document.createElement('canvas');
        canvas.width = Math.round(img.width * scale);
        canvas.height = Math.round(img.height * scale);
        canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
        canvas.toBlob(function (blob) {
          var name = (file.name || 'foto').replace(/\.[^.]+$/, '') + '.jpg';
          resolve(blob ? new File([blob], name, { type: 'image/jpeg' }) : file);
        }, 'image/jpeg', 0.82);
      };
      img.onerror = function () { resolve(file); };
      img.src = URL.createObjectURL(file);
    });
  }

  function addFiles(files) {
    var images = Array.prototype.filter.call(files, function (f) { return f.type.indexOf('image/') === 0; });
    images = images.slice(0, MAX_PHOTOS - photos.length);
    Promise.all(images.map(shrink)).then(function (shrunk) {
      photos = photos.concat(shrunk);
      syncInput();
    });
  }

  dropZone.addEventListener('click', function () { fileInput.click(); });
  dropZone.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fileInput.click(); } });
  fileInput.addEventListener('change', function () {
    // The dialog replaces the input's files: keep the earlier ones too.
    addFiles(Array.prototype.slice.call(fileInput.files));
  });
  ['dragenter', 'dragover'].forEach(function (name) {
    dropZone.addEventListener(name, function (e) { e.preventDefault(); dropZone.classList.add('is-over'); });
  });
  ['dragleave', 'drop'].forEach(function (name) {
    dropZone.addEventListener(name, function () { dropZone.classList.remove('is-over'); });
  });
  dropZone.addEventListener('drop', function (e) { e.preventDefault(); addFiles(e.dataTransfer.files); });
  // Images pasted anywhere on the page (Ctrl+V of a copied WhatsApp photo).
  document.addEventListener('paste', function (e) {
    var items = (e.clipboardData && e.clipboardData.files) || [];
    if (items.length) addFiles(items);
  });
})();
