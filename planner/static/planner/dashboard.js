(() => {
  'use strict';
  const form = document.getElementById('route-form');
  const planButton = document.getElementById('plan-button');
  const formStatus = document.getElementById('form-status');
  const results = document.getElementById('results');
  const errorPanel = document.getElementById('error-panel');
  const errorMessage = document.getElementById('error-message');
  const mapStatus = document.getElementById('map-status-text');
  const mapStatusWrap = document.querySelector('.map-status');
  let map = null;
  let routeLayer = null;
  let markerLayer = null;
  let currentBounds = null;

  function initMap() {
    if (map || !window.L) return;
    map = L.map('map', { zoomControl: true, scrollWheelZoom: false, preferCanvas: true });
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors'
    }).addTo(map);
    map.setView([39.5, -98.35], 4);
    routeLayer = L.layerGroup().addTo(map);
    markerLayer = L.layerGroup().addTo(map);
  }

  function safeNode(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function markerIcon(kind, label) {
    const className = kind === 'origin' ? 'route-pin route-pin-origin' :
      kind === 'destination' ? 'route-pin route-pin-destination' : 'route-pin route-pin-fuel';
    return L.divIcon({ className: '', html: `<span class="${className}">${label}</span>`, iconSize: [28, 28], iconAnchor: [14, 14] });
  }

  function showError(message) {
    errorMessage.textContent = message || 'Please check your locations and try again.';
    errorPanel.hidden = false;
    errorPanel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function money(value) {
    if (value === null || value === undefined || value === '') return 'Not available';
    const number = Number(value);
    return Number.isFinite(number) ? new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(number) : 'Not available';
  }

  function pricePerGallon(value) {
    if (value === null || value === undefined || value === '') return 'Not available';
    const n = Number(value);
    return Number.isFinite(n) ? new Intl.NumberFormat('en-US', {
      style: 'currency', currency: 'USD', minimumFractionDigits: 3, maximumFractionDigits: 3
    }).format(n) : 'Not available';
  }

  function number(value, digits = 1) {
    const n = Number(value);
    return Number.isFinite(n) ? n.toLocaleString('en-US', { maximumFractionDigits: digits }) : '—';
  }

  function addMarker(lat, lon, kind, label, tooltipText) {
    const marker = L.marker([lat, lon], { icon: markerIcon(kind, label), keyboard: true });
    const tooltip = safeNode('span', '', tooltipText);
    marker.bindTooltip(tooltip, { direction: 'top', offset: [0, -10] });
    marker.addTo(markerLayer);
    return marker;
  }

  function renderMap(data) {
    initMap();
    if (!map) throw new Error('The map library could not be loaded. Check your internet connection.');
    routeLayer.clearLayers();
    markerLayer.clearLayers();
    const routeLatLngs = data.route.geometry.map((point) => [Number(point[1]), Number(point[0])]);
    const routeLine = L.polyline(routeLatLngs, { color: '#55c8e8', weight: 5, opacity: .92, lineCap: 'round', lineJoin: 'round' });
    routeLine.addTo(routeLayer);
    const start = data.route.start;
    const finish = data.route.finish;
    addMarker(start.latitude, start.longitude, 'origin', 'A', `Start · ${start.label}`);
    addMarker(finish.latitude, finish.longitude, 'destination', 'B', `Finish · ${finish.label}`);
    (data.fuel_stops || []).forEach((stop, index) => {
      addMarker(stop.latitude, stop.longitude, 'fuel', String(index + 1), `${stop.name} · ${stop.city}, ${stop.state} · ${pricePerGallon(stop.price_per_gallon)}/gal`);
    });
    if (data.initial_fill_location) {
      const s = data.initial_fill_location;
      addMarker(s.latitude, s.longitude, 'origin', 'F', `Initial fill · ${s.name} · ${pricePerGallon(s.price_per_gallon)}/gal`);
    }
    currentBounds = routeLine.getBounds();
    map.fitBounds(currentBounds, { padding: [28, 28], maxZoom: 12 });
    mapStatus.textContent = 'Route loaded';
    mapStatusWrap.classList.add('ready');
    setTimeout(() => map.invalidateSize(), 100);
  }

  function renderStops(stops) {
    const list = document.getElementById('stop-list');
    list.replaceChildren();
    document.getElementById('stop-count-label').textContent = `${stops.length} STOP${stops.length === 1 ? '' : 'S'}`;
    if (!stops.length) {
      list.appendChild(safeNode('div', 'empty-state', 'No en-route purchase is required for this trip with the assumed starting tank.'));
      return;
    }
    stops.forEach((stop, index) => {
      const row = safeNode('div', 'stop-item');
      row.appendChild(safeNode('span', 'stop-number', String(index + 1).padStart(2, '0')));
      const info = safeNode('div', 'stop-info');
      info.appendChild(safeNode('strong', '', stop.name || 'Fuel station'));
      info.appendChild(safeNode('small', '', `${stop.city}, ${stop.state} · ${number(stop.along_route_miles)} route mi`));
      info.appendChild(safeNode('small', 'stop-reason', stop.reason || 'Recommended refuelling point'));
      const price = safeNode('div', 'stop-price');
      price.appendChild(safeNode('strong', '', money(stop.cost)));
      price.appendChild(safeNode('small', '', `${number(stop.gallons, 3)} gal · ${pricePerGallon(stop.price_per_gallon)}/gal`));
      row.append(info, price);
      list.appendChild(row);
    });
  }

  function renderResults(data) {
    const fuel = data.fuel;
    document.getElementById('metric-distance').textContent = number(data.route.distance_miles, 0);
    const totalMinutes = Number(data.route.duration_minutes) || 0;
    const hours = Math.floor(totalMinutes / 60);
    const mins = Math.round(totalMinutes % 60);
    document.getElementById('metric-duration').textContent = `${hours}h ${mins}m`;
    document.getElementById('metric-stops').textContent = String(data.fuel_stops.length);
    document.getElementById('metric-cost').textContent = fuel.cost_complete ? money(fuel.total_fuel_cost) : `${money(fuel.known_fuel_cost)}*`;
    document.getElementById('metric-cost-note').textContent = fuel.cost_complete ? 'includes the starting 50-gallon fill' : '*starting tank cost is not known';
    document.getElementById('breakdown-start').textContent = fuel.initial_fuel_cost_included ? money(fuel.initial_fuel_cost) : 'Not included';
    document.getElementById('breakdown-enroute').textContent = money(fuel.enroute_fuel_cost);
    document.getElementById('breakdown-consumed').textContent = `${number(fuel.fuel_consumed_gallons, 3)} gal`;
    document.getElementById('breakdown-remaining').textContent = `${number(fuel.fuel_left_on_arrival_gallons, 3)} gal`;
    document.getElementById('breakdown-total').textContent = fuel.cost_complete ? money(fuel.total_fuel_cost) : `${money(fuel.known_fuel_cost)}*`;
    const warning = document.getElementById('cost-warning');
    warning.hidden = fuel.cost_complete;
    warning.textContent = 'Starting fuel price was unavailable. The displayed known spend excludes the initial 50-gallon tank. Add a starting tank price or geocode a nearby station to calculate a complete amount.';
    document.getElementById('assumptions-text').textContent = data.assumptions.join(' ');
    const coverageWarning = document.getElementById('coverage-warning');
    const summary = data.summary || {};
    const matched = Number(summary.fuel_places_price_matched || 0);
    const pages = Number(summary.fuel_places_pages_fetched || 1);
    if (summary.fuel_places_pagination_incomplete) {
      coverageWarning.textContent = `The next Places page could not be loaded. ${matched} stations matched uniquely to CSV prices; this plan uses partial discovery and may miss cheaper stations.`;
      coverageWarning.hidden = false;
    } else if (summary.fuel_places_search_truncated) {
      coverageWarning.textContent = `Fuel discovery reached the ${pages * 500}-result search cap across ${pages} pages. ${matched} stations matched uniquely to CSV prices. The plan is optimized only over these discovered, matched candidates and is not a guaranteed global minimum.`;
      coverageWarning.hidden = false;
    } else if (matched < 10) {
      coverageWarning.textContent = `Only ${matched} fuel places matched uniquely to supplied CSV prices. The plan may be limited by available station-price matches.`;
      coverageWarning.hidden = false;
    } else {
      coverageWarning.hidden = true;
      coverageWarning.textContent = '';
    }
    renderStops(data.fuel_stops || []);
    results.hidden = false;
    results.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  async function submitRoute(event) {
    event.preventDefault();
    errorPanel.hidden = true;
    results.hidden = true;
    const start = document.getElementById('start').value.trim();
    const finish = document.getElementById('finish').value.trim();
    const priceText = document.getElementById('initial-price').value.trim();
    if (!start || !finish) { showError('Enter both a starting location and a destination.'); return; }
    const payload = {
      start,
      finish,
      corridor_miles: Number(document.getElementById('corridor').value),
      price_policy: document.getElementById('policy').value
    };
    if (priceText) {
      const initialPrice = Number(priceText);
      if (!Number.isFinite(initialPrice) || initialPrice <= 0 || initialPrice > 10) {
        showError('Starting tank price must be between $0.01 and $10.00 per gallon.'); return;
      }
      payload.initial_fuel_price_per_gallon = initialPrice;
    }
    planButton.disabled = true;
    planButton.querySelector('span:first-child').textContent = 'Planning your route…';
    formStatus.textContent = 'Resolving locations, calculating route and optimizing fuel stops…';
    mapStatus.textContent = 'Calculating';
    mapStatusWrap.classList.remove('ready');
    if (routeLayer) routeLayer.clearLayers();
    if (markerLayer) markerLayer.clearLayers();
    currentBounds = null;
    try {
      const response = await fetch('/api/v1/route-plan/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
        body: JSON.stringify(payload),
        credentials: 'same-origin'
      });
      const data = await response.json();
      if (!response.ok) {
        const message = data?.error?.fields ? Object.values(data.error.fields).flat().join(' ') : data?.error?.message;
        throw new Error(message || 'The route service returned an error.');
      }
      renderMap(data);
      renderResults(data);
      errorPanel.hidden = true;
      errorMessage.textContent = '';
      formStatus.textContent = 'Your fuel plan is ready. Change either location to run another scenario.';
    } catch (error) {
      mapStatus.textContent = 'Route unavailable';
      formStatus.textContent = 'The route could not be calculated.';
      showError(error.message || 'An unexpected error occurred.');
    } finally {
      planButton.disabled = false;
      planButton.querySelector('span:first-child').textContent = 'Find my fuel plan';
    }
  }

  form.addEventListener('submit', submitRoute);
  document.querySelectorAll('.quick-routes button').forEach((button) => {
    button.addEventListener('click', () => {
      document.getElementById('start').value = button.dataset.start;
      document.getElementById('finish').value = button.dataset.finish;
      document.getElementById('start').focus();
    });
  });
  document.getElementById('fit-map').addEventListener('click', () => {
    if (map && currentBounds) map.fitBounds(currentBounds, { padding: [28, 28] });
  });
  document.getElementById('dismiss-error').addEventListener('click', () => { errorPanel.hidden = true; });
  initMap();
})();
