/* ================================================================
   MDA COMMAND CENTER — app.js
   Leaflet map, WebSocket client, vessel tracking, alert feed
   ================================================================ */

// =================== MAP SETUP ===================
const map = L.map('map', {
    center: [14.0, 76.0],    // India center
    zoom: 5,
    minZoom: 4,
    maxZoom: 14,
    zoomControl: false,
    worldCopyJump: false,
    maxBounds: [[-10, 40], [40, 110]],
    maxBoundsViscosity: 1.0
});

L.control.zoom({ position: 'bottomright' }).addTo(map);

L.tileLayer('https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png', {
    attribution: '&copy; OpenStreetMap &copy; CARTO',
    subdomains: 'abcd',
    maxZoom: 20,
    noWrap: true
}).addTo(map);

// =================== EEZ BOUNDARY (India - simplified) ===================
const eezCoords = [
    [6.0, 72.0], [6.0, 80.0], [8.0, 82.0], [10.0, 84.0],
    [13.0, 84.0], [15.0, 82.0], [18.0, 85.0], [20.0, 88.0],
    [21.5, 89.0], [21.5, 87.0], [20.0, 72.0], [22.0, 69.0],
    [23.0, 68.0], [22.5, 66.0], [20.0, 65.0], [16.0, 66.0],
    [12.0, 69.0], [8.0, 72.0], [6.0, 72.0]
];

L.polygon(eezCoords, {
    color: '#f59e0b',
    weight: 1.5,
    dashArray: '6 4',
    fillOpacity: 0.03,
    interactive: false
}).addTo(map).bindTooltip("India's Exclusive Economic Zone (EEZ)", {
    sticky: true, className: 'eez-tooltip'
});

// =================== RESTRICTED ZONE (Arabian Sea) ===================
const restrictedZone = L.rectangle(
    [[14.0, 68.0], [18.0, 72.0]],
    {
        color: '#ef4444',
        weight: 2,
        dashArray: '5 4',
        fillOpacity: 0.07,
        interactive: true
    }
).addTo(map);

restrictedZone.bindPopup(`
    <div style="min-width:180px">
        <strong style="color:#ef4444">⛔ Restricted Marine Area</strong><br>
        <span style="font-size:11px;color:#94a3b8">Arabian Sea Protected Zone<br>
        Unauthorized fishing strictly prohibited<br>
        Lat 14°–18°N · Lon 68°–72°E</span>
    </div>
`);

// =================== STATE ===================
let markers = {};
let currentFilter = 'all';
let selectedVid = null;
let allAlertKeys = new Set();

// =================== UTILS ===================
function riskColor(score) {
    if (score >= 70) return '#ef4444';
    if (score >= 35) return '#f59e0b';
    return '#10b981';
}

function vesselIcon(v) {
    let color = '#3b82f6';
    let glow  = '#3b82f6';
    let size  = 12;

    if (v.is_dark) {
        color = '#a855f7'; glow = '#a855f7'; size = 14;
    } else if (v.risk_score >= 70) {
        color = '#ef4444'; glow = '#ef4444'; size = 14;
    } else if (v.risk_score >= 35) {
        color = '#f59e0b'; glow = '#f59e0b'; size = 12;
    } else if (v.v_type === 'Patrol') {
        color = '#06b6d4'; glow = '#06b6d4';
    }

    const pulse = v.risk_score >= 35 ? `animation: mda-pulse 1.5s ease-in-out infinite;` : '';

    const html = `
        <div style="
            width:${size}px; height:${size}px;
            background:${color};
            border-radius:50%;
            border:2px solid rgba(255,255,255,0.55);
            box-shadow: 0 0 10px ${glow}, 0 0 4px ${glow};
            ${pulse}
            cursor:pointer;
        "></div>`;

    return L.divIcon({
        className: '',
        html,
        iconSize: [size, size],
        iconAnchor: [size / 2, size / 2]
    });
}

// =================== FILTER ===================
document.querySelectorAll('.filter-chip').forEach(chip => {
    chip.addEventListener('click', () => {
        document.querySelectorAll('.filter-chip').forEach(c => c.classList.remove('active'));
        chip.classList.add('active');
        currentFilter = chip.querySelector('input').value;
        applyFilter();
    });
});

function applyFilter() {
    Object.entries(markers).forEach(([vid, m]) => {
        const v = m._vesselData;
        if (!v) return;
        let show = true;
        if (currentFilter === 'normal')    show = v.status === 'normal' && !v.is_dark;
        if (currentFilter === 'suspicious') show = v.status === 'suspicious';
        if (currentFilter === 'dark')      show = v.is_dark;
        show ? m.addTo(map) : map.removeLayer(m);
    });
}

// =================== VESSEL INFO PANEL ===================
function showVesselInfo(v) {
    selectedVid = v.v_id;
    const panel = document.getElementById('vessel-info-panel');
    const body  = document.getElementById('vessel-info-body');
    panel.style.display = '';

    const riskC   = riskColor(v.risk_score);
    const statusTx = v.is_dark ? '👻 Dark (No AIS)' : v.status === 'suspicious' ? '⚠️ Suspicious' : '✅ Normal';
    const fillW   = v.risk_score + '%';

    body.innerHTML = `
        <div class="vi-row"><span class="vi-key">Vessel ID</span><span class="vi-val">${v.v_id}</span></div>
        <div class="vi-row"><span class="vi-key">Type</span><span class="vi-val">${v.v_type || '—'}</span></div>
        <div class="vi-row"><span class="vi-key">Flag</span><span class="vi-val">${v.flag || '—'}</span></div>
        <div class="vi-row"><span class="vi-key">MMSI</span><span class="vi-val" style="font-size:10px">${v.mmsi || '—'}</span></div>
        <div class="vi-row"><span class="vi-key">Speed</span><span class="vi-val">${v.speed?.toFixed(1)} kn</span></div>
        <div class="vi-row"><span class="vi-key">Heading</span><span class="vi-val">${v.heading?.toFixed(0)}°</span></div>
        <div class="vi-row"><span class="vi-key">Position</span><span class="vi-val" style="font-size:10px">${v.lat?.toFixed(3)}°N ${v.lon?.toFixed(3)}°E</span></div>
        <div class="vi-row"><span class="vi-key">Status</span><span class="vi-val">${statusTx}</span></div>
        <div class="risk-bar-wrap">
            <div class="risk-bar-label">Risk Score — ${v.risk_score}/100</div>
            <div class="risk-bar">
                <div class="risk-fill" style="width:${fillW}; background:${riskC}"></div>
            </div>
        </div>
    `;
}

// =================== MARKER UPDATE ===================
function updateMarkers(tracked) {
    const currentIds = new Set(tracked.map(v => v.v_id));

    // Remove stale
    Object.keys(markers).forEach(vid => {
        if (!currentIds.has(vid)) {
            map.removeLayer(markers[vid]);
            delete markers[vid];
        }
    });

    tracked.forEach(v => {
        const ll   = [v.lat, v.lon];
        const icon = vesselIcon(v);

        const popupHtml = `
            <div style="min-width:180px">
                <div style="font-weight:700;font-size:13px;margin-bottom:6px">${v.v_id}</div>
                <div style="font-size:11px;color:#94a3b8;line-height:1.8">
                    Type: <b style="color:#e2e8f0">${v.v_type}</b> &nbsp;|&nbsp;
                    Flag: <b style="color:#e2e8f0">${v.flag}</b><br>
                    Speed: <b style="color:#e2e8f0">${v.speed?.toFixed(1)} kn</b> &nbsp;|&nbsp;
                    Hdg: <b style="color:#e2e8f0">${v.heading?.toFixed(0)}°</b><br>
                    AIS: <b style="color:${v.is_dark ? '#a855f7' : '#10b981'}">${v.is_dark ? 'OFF (Dark)' : 'ON'}</b>
                </div>
                <div style="margin-top:8px">
                    <div style="font-size:9px;color:#64748b;margin-bottom:3px;letter-spacing:1px;text-transform:uppercase">Risk Score</div>
                    <div style="background:#1e2a3a;border-radius:3px;height:5px;overflow:hidden">
                        <div style="width:${v.risk_score}%;height:100%;background:${riskColor(v.risk_score)};border-radius:3px;transition:width .5s"></div>
                    </div>
                    <div style="font-size:10px;color:${riskColor(v.risk_score)};margin-top:2px;font-weight:700">${v.risk_score}/100</div>
                </div>
            </div>`;

        if (markers[v.v_id]) {
            markers[v.v_id].setLatLng(ll);
            markers[v.v_id].setIcon(icon);
            markers[v.v_id].getPopup()?.setContent(popupHtml);
        } else {
            const m = L.marker(ll, { icon })
                .bindPopup(popupHtml, { maxWidth: 220 })
                .addTo(map);
            m.on('click', () => showVesselInfo(v));
            markers[v.v_id] = m;
        }

        markers[v.v_id]._vesselData = v;

        // Refresh selected vessel info if it's this one
        if (selectedVid === v.v_id) showVesselInfo(v);
    });

    applyFilter();
}

// =================== SUMMARY ===================
function updateSummary(s) {
    document.getElementById('s-total').textContent     = s.total;
    document.getElementById('s-normal').textContent    = s.normal;
    document.getElementById('s-suspicious').textContent = s.suspicious;
    document.getElementById('s-dark').textContent      = s.dark_vessels;
}

// =================== ALERTS ===================
const alertsFeed = document.getElementById('alerts-feed');

function updateAlerts(alerts) {
    document.getElementById('alert-badge').textContent = alerts.length;

    alerts.forEach(a => {
        const key = `${a.v_id}-${a.type}`;
        if (allAlertKeys.has(key)) return;
        allAlertKeys.add(key);

        // Remove empty state
        document.getElementById('empty-state')?.remove();

        const card = document.createElement('div');
        card.className = `alert-card ${a.severity}`;
        card.innerHTML = `
            <div class="ac-top">
                <span class="ac-type">${a.type.replace(/_/g, ' ')}</span>
                <span class="ac-vid" title="${a.v_id}">${a.v_id}</span>
                <span class="ac-time">${a.time || ''}</span>
            </div>
            <div class="ac-msg">${a.message}</div>`;

        // Click to pan map
        card.style.cursor = 'pointer';
        card.addEventListener('click', () => {
            if (a.lat && a.lon) map.panTo([a.lat, a.lon], { animate: true });
        });

        alertsFeed.prepend(card);

        // Keep max 60 cards
        while (alertsFeed.children.length > 60) alertsFeed.lastChild.remove();
    });
}

// Empty state initial
alertsFeed.innerHTML = `<div id="empty-state" class="empty-alerts">
    <span class="eye">👁</span>
    <p>Scanning for anomalies…</p>
</div>`;

// Clear button
document.getElementById('clear-alerts-btn').addEventListener('click', () => {
    alertsFeed.innerHTML = `<div id="empty-state" class="empty-alerts">
        <span class="eye">👁</span>
        <p>Alert feed cleared.</p>
    </div>`;
    allAlertKeys.clear();
    document.getElementById('alert-badge').textContent = '0';
});

// =================== LIVE CLOCK ===================
function updateClock() {
    const now = new Date();
    const h = String(now.getHours()).padStart(2,'0');
    const m = String(now.getMinutes()).padStart(2,'0');
    const s = String(now.getSeconds()).padStart(2,'0');
    document.getElementById('live-clock').textContent = `${h}:${m}:${s}`;
}
setInterval(updateClock, 1000);
updateClock();

// =================== WEBSOCKET ===================
const connDot   = document.querySelector('#conn-status .dot');
const connLabel = document.getElementById('conn-label');

function setConnStatus(connected) {
    connDot.className   = `dot ${connected ? 'connected' : 'disconnected'}`;
    connLabel.textContent = connected ? 'LIVE' : 'RECONNECTING…';
}

function connect() {
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws    = new WebSocket(`${proto}//${location.host}/ws`);

    ws.onopen  = () => setConnStatus(true);
    ws.onclose = () => { setConnStatus(false); setTimeout(connect, 2000); };
    ws.onerror = () => ws.close();

    ws.onmessage = e => {
        const data = JSON.parse(e.data);
        if (data.tracked) updateMarkers(data.tracked);
        if (data.summary) updateSummary(data.summary);
        if (data.alerts)  updateAlerts(data.alerts);
        if (data.tick !== undefined) document.getElementById('tick-counter').textContent = data.tick;
    };
}

connect();

// =================== INJECT PULSE ANIMATION ===================
const style = document.createElement('style');
style.textContent = `
@keyframes mda-pulse {
    0%, 100% { box-shadow: 0 0 10px currentColor, 0 0 4px currentColor; }
    50% { box-shadow: 0 0 18px currentColor, 0 0 8px currentColor; }
}
`;
document.head.appendChild(style);
