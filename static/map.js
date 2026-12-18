const form = document.querySelector('form');
const submit = form.querySelector('.primary');
const originInput = form.elements.origin;
const destination = form.elements.destination;
function edited() {
  submit.textContent = 'Check live trip →';
  form.elements.preferred.value = '';
  const result = document.querySelector('.status small');
  if (result) {
    document.querySelectorAll('.status small').forEach(label => {
      label.textContent = 'Previous trip · Check again for updated results';
    });
  }
}
form.addEventListener('input', edited);
document.querySelector('#swap').onclick = () => {
  [originInput.value, destination.value] = [destination.value, originInput.value];
  edited();
};
form.onsubmit = () => {
  submit.textContent = 'Checking your trip…';
  submit.disabled = true;
};
window.addEventListener('pageshow', () => {
  if (submit.disabled) {
    submit.disabled = false;
    edited();
  }
});

const trip = document.querySelector('#trip');
if (trip) {
  const canvas = document.querySelector('#map');
  const buttons = document.querySelectorAll('.route');
  const mapView = window.L ? drawMap(JSON.parse(trip.textContent)) : null;
  function choose(button) {
    const name = button.dataset.route;
    form.elements.preferred.value = name;
    mapView?.showSignals(name);
    for (const panel of document.querySelectorAll('[data-plan]')) {
      panel.hidden = panel.dataset.plan !== name;
    }
    for (const item of buttons) {
      const selected = item === button;
      item.setAttribute('aria-pressed', String(selected));
      const line = mapView?.lines[item.dataset.route];
      if (line) {
        line.setStyle({weight:selected ? 6 : 4, opacity:selected ? 1 : .52});
        if (selected) line.bringToFront();
      }
    }
  }
  for (const button of buttons) {
    button.onclick = () => choose(button);
    mapView?.lines[button.dataset.route]?.on('click', () => choose(button));
    if (button.getAttribute('aria-pressed') === 'true') choose(button);
  }
  if (!window.L) {

    canvas.textContent = 'Map unavailable. See the route and rental details on this page.';
    document.querySelector('.controls').hidden = true;
  }
}

function drawMap({start, end, routes, rides}) {
  document.querySelector('#map').textContent = '';
  const map = L.map('map', {scrollWheelZoom:false, maxZoom:16});
  const notice = document.querySelector('#notice');
  const tiles = 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/';
  for (const name of ['Base', 'Reference']) {
    L.tileLayer(tiles + 'World_Light_Gray_' + name + '/MapServer/tile/{z}/{y}/{x}', {
      attribution:'Tiles © Esri · Routing © OpenStreetMap contributors · BRouter · DC GIS'
    }).on('tileerror', () => { document.querySelector('#tile-notice').textContent = 'Some background map tiles are unavailable.'; }).addTo(map);
  }
  const bounds = L.latLngBounds([start,end]);
  const lines = {};
  for (const [name, route] of Object.entries(routes)) {
    const dashed = name === 'Speed-Focused Route';
    lines[name] = L.polyline(route.path, {
      color:dashed ? '#794dce' : '#007557', dashArray:dashed ? '9 8' : null, weight:5
    }).bindTooltip([name, ...route.labels].join(' · ')).addTo(map);
    bounds.extend(lines[name].getBounds());
  }
  map.fitBounds(bounds, {padding:[34,34]});
  for (const [point, label] of [[start,'A'],[end,'B']]) {
    L.marker(point,{title:label==='A'?'Start':'Destination',
      icon:L.divIcon({className:'pin', html:label, iconSize:[30,30]})}).addTo(map);
  }
  const rentals = L.layerGroup();
  for (const row of [...rides.pickups, ...rides.returns, ...rides.lime]) {
    const tip = document.createElement('span');
    tip.textContent = row.name ? row.name + ' · ' + row.bikes + ' bikes · ' + row.docks + ' docks'
      : 'Lime ' + row.kind + ' · ' + (row.range == null ? 'range unknown' : row.range.toFixed(1)+' km range');
    L.circleMarker(row.point,{radius:7,color:'white',weight:2,fillOpacity:1,
      fillColor:row.name ? '#b02644' : '#438712'}).bindTooltip(tip).addTo(rentals);
  }
  document.querySelector('#markers').onchange = event => {
    if (event.target.checked) {
      rentals.addTo(map);
      const all = L.latLngBounds(bounds.getSouthWest(),bounds.getNorthEast());
      rentals.eachLayer(marker => all.extend(marker.getLatLng()));
      map.fitBounds(all,{padding:[24,24]});
    } else {
      rentals.remove();
      map.fitBounds(bounds,{padding:[34,34]});
    }
  };

  const lanes = L.layerGroup();
  const toggle = document.querySelector('#lanes');
  let legend = '';
  toggle.onchange = async () => {
    if (!toggle.checked) {
      notice.textContent = '';
      return lanes.remove();
    }
    notice.textContent = legend;
    lanes.addTo(map);
    if (lanes.getLayers().length) return;
    toggle.disabled = true;
    notice.textContent = 'Loading DC lanes and trails…';
    const box = bounds.pad(.1).toBBoxString();
    const failures = [];
    await Promise.all([2,4].map(async id => {
      const query = new URLSearchParams({geometry:box,geometryType:'esriGeometryEnvelope',
        spatialRel:'esriSpatialRelIntersects',where:'1=1',inSR:4326,outSR:4326,
        outFields:'OBJECTID',geometryPrecision:5,f:'geojson'});
      try {
        const url = 'https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Transportation_Bikes_Trails_WebMercator/MapServer/';
        const res = await fetch(url+id+'/query?'+query,{signal:AbortSignal.timeout(8500)});
        const data = await res.json();
        if (!data.features || data.exceededTransferLimit || data.properties?.exceededTransferLimit) throw Error();
        L.geoJSON(data,{interactive:false,style:{color:id===2?'#2685ac':'#ab6920',weight:2}}).addTo(lanes).bringToBack();
      } catch {
        failures.push(id===2?'Bike lanes':'Trails');
      }
    }));
    legend = failures.length ? failures.join(' and ')+' unavailable.' : 'Blue lines show bike lanes. Brown lines show trails.';
    notice.textContent = legend;
    toggle.disabled = false;
  };
  const signalToggle = document.querySelector('#signals');
  const signalLayer = L.layerGroup().addTo(map);
  function showSignals(name) {
    signalLayer.clearLayers();
    if (!signalToggle?.checked) return;
    for (const [index, signal] of routes[name].signals.entries()) {
      const tip = document.createElement('span');
      tip.textContent = (index + 1) + '. ' + signal.name;
      L.circleMarker(signal.point, {
        radius: 5, color: '#342708', weight: 1.8, fillColor: '#ffd443', fillOpacity: 1
      }).bindTooltip(tip).bindPopup(tip.cloneNode(true)).addTo(signalLayer);
    }
  }
  if (signalToggle) {
    signalToggle.onchange = () => showSignals(form.elements.preferred.value);
  }
  return {lines, showSignals};
}
