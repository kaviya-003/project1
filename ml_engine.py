import pandas as pd
from sklearn.ensemble import IsolationForest
import math
import time
from shapely.geometry import Point, Polygon, MultiPolygon

# India's EEZ restricted fishing zone (Arabian Sea)
RESTRICTED_ZONE = {
    "lat_min": 14.0, "lat_max": 18.0,
    "lon_min": 68.0, "lon_max": 72.0
}

# --- Land Boundaries (must match simulator) ---
INDIA_LAND = Polygon([
    (23.6, 68.1), (23.0, 70.0), (20.0, 72.0), (17.5, 73.0), (14.0, 73.5), 
    (10.0, 75.5), (8.1, 77.3), (10.0, 79.8), (13.0, 80.3), (17.0, 82.5), 
    (20.0, 86.5), (22.5, 88.5), (25.0, 89.0), (25.0, 68.1), (23.6, 68.1)
])
SRI_LANKA_LAND = Polygon([
    (9.8, 80.2), (9.0, 79.5), (5.9, 80.5), (7.5, 81.8), (9.8, 80.2)
])
PAKISTAN_LAND = Polygon([
    (25.0, 61.5), (24.8, 66.5), (24.0, 67.5), (23.6, 68.1), (25.0, 68.1), (25.0, 61.5)
])
LAND_MASK = MultiPolygon([INDIA_LAND, SRI_LANKA_LAND, PAKISTAN_LAND])


def is_land(lat, lon):
    """Check if a point is on land."""
    return LAND_MASK.contains(Point(lat, lon))


# Known shipping lanes (must match simulator)
SHIPPING_LANES = {
    "Mumbai-Colombo": [(18.9, 72.8), (15.0, 73.5), (10.0, 76.0), (7.0, 79.8)],
    "Chennai-Singapore": [(13.0, 80.3), (10.0, 82.0), (7.0, 85.0), (5.0, 90.0)],
    "Kochi-Gulf": [(9.9, 76.2), (12.0, 72.0), (16.0, 68.0), (22.0, 60.0)],
}

RENDEZVOUS_THRESHOLD_DEG = 0.15   # ~16 km
ROUTE_DEVIATION_THRESHOLD = 2.5   # degrees off lane corridor


class MLEngine:
    def __init__(self):
        # Isolation Forest trained on normal kinematic profiles
        self.speed_model = IsolationForest(contamination=0.08, random_state=42, n_estimators=150)
        normal_speeds = [12, 11, 13, 14, 10, 15, 9, 8, 16, 7, 11.5, 13.5, 12.2, 10.8, 14.5]
        dummy = pd.DataFrame({"speed": normal_speeds * 5})
        self.speed_model.fit(dummy)

        self.alert_dedup = set()
        self.alert_history = {}
        self.ais_gap_tracker = {}  # v_id -> last_seen_timestamp

    # ── Risk score calculation ──────────────────────────────
    def _risk_score(self, vessel, alerts_for_vessel):
        score = 0
        if vessel.get("is_dark"):
            score += 40
        if vessel.get("speed", 10) < 2:
            score += 20
        if vessel.get("state") in ("fishing_illegal", "fishing_suspicious"):
            score += 30
        if vessel.get("state") == "rendezvous":
            score += 25
        if vessel.get("state") == "deviating":
            score += 20
        if vessel.get("state") == "ais_intermittent":
            score += 15
        if vessel.get("flag") in ("??", "UNKNOWN"):
            score += 10
        for a in alerts_for_vessel:
            if a["type"] == "EEZ_VIOLATION":
                score += 15
            elif a["type"] == "DARK_VESSEL":
                score += 15
            elif a["type"] == "RENDEZVOUS":
                score += 20
            elif a["type"] == "ROUTE_DEVIATION":
                score += 15
            elif a["type"] == "AIS_ANOMALY":
                score += 10
            elif a["type"] == "SMUGGLING_PATTERN":
                score += 25
        return min(score, 100)

    # ── Utility ─────────────────────────────────────────────
    def _in_restricted_zone(self, lat, lon):
        return (RESTRICTED_ZONE["lat_min"] <= lat <= RESTRICTED_ZONE["lat_max"] and
                RESTRICTED_ZONE["lon_min"] <= lon <= RESTRICTED_ZONE["lon_max"])

    def _dedup_alert(self, key):
        if key in self.alert_dedup:
            return False
        self.alert_dedup.add(key)
        self.alert_history[key] = time.time()
        return True

    def _min_dist_to_lane(self, lat, lon, lane_name):
        """Distance from a point to the nearest segment on a shipping lane."""
        if lane_name not in SHIPPING_LANES:
            return None
        wps = SHIPPING_LANES[lane_name]
        min_d = float('inf')
        for i in range(len(wps) - 1):
            d = self._point_to_segment_dist(lat, lon, wps[i][0], wps[i][1], wps[i+1][0], wps[i+1][1])
            if d < min_d:
                min_d = d
        return min_d

    @staticmethod
    def _point_to_segment_dist(px, py, ax, ay, bx, by):
        dx, dy = bx - ax, by - ay
        if dx == 0 and dy == 0:
            return math.hypot(px - ax, py - ay)
        t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
        proj_x = ax + t * dx
        proj_y = ay + t * dy
        return math.hypot(px - proj_x, py - proj_y)

    def _detect_fishing_pattern(self, history):
        """Detect zig-zag trawling pattern from heading changes in history."""
        if len(history) < 6:
            return False
        # Check if vessel has been slow and changing direction
        recent = history[-6:]
        speeds = [h[2] for h in recent if len(h) > 2]
        if not speeds:
            return False
        avg_speed = sum(speeds) / len(speeds)
        if avg_speed > 5:
            return False
        # Check for heading reversals (zig-zag)
        lats = [h[0] for h in recent]
        direction_changes = 0
        for i in range(2, len(lats)):
            d1 = lats[i-1] - lats[i-2]
            d2 = lats[i] - lats[i-1]
            if d1 * d2 < 0:
                direction_changes += 1
        return direction_changes >= 2

    # ── Main detection pipeline ─────────────────────────────
    def detect_anomalies(self, ais_data, sar_data):
        alerts = []
        tracked_vessels = []
        vessel_alerts = {}  # v_id -> list of alerts

        if not ais_data and not sar_data:
            return {"alerts": [], "tracked": [], "summary": self._empty_summary()}

        now = time.time()

        # ═══════════════════════════════════════════════════
        # 1. KINEMATIC ANOMALY (Speed analysis via Isolation Forest)
        # ═══════════════════════════════════════════════════
        if ais_data:
            df = pd.DataFrame(ais_data)
            preds = self.speed_model.predict(df[["speed"]])
            df["anomaly"] = preds

            for _, row in df.iterrows():
                vid = row["v_id"]
                vessel_alerts.setdefault(vid, [])

                # ── Suspicious stop ──
                if row["anomaly"] == -1 and row["speed"] < 2:
                    key = f"STOP_{vid}"
                    if self._dedup_alert(key):
                        a = {
                            "type": "SUSPICIOUS_STOP",
                            "severity": "high",
                            "v_id": vid,
                            "lat": row["lat"], "lon": row["lon"],
                            "message": f"⚠️ {vid} has stopped in open waters ({row['speed']:.1f} kn). "
                                       f"Possible rendezvous or cargo transfer operation.",
                            "time": time.strftime("%H:%M:%S")
                        }
                        alerts.append(a)
                        vessel_alerts[vid].append(a)

                # ── EEZ / Restricted zone violation ──
                if self._in_restricted_zone(row["lat"], row["lon"]):
                    key = f"EEZ_{vid}"
                    if self._dedup_alert(key):
                        a = {
                            "type": "EEZ_VIOLATION",
                            "severity": "critical",
                            "v_id": vid,
                            "lat": row["lat"], "lon": row["lon"],
                            "message": f"🚨 {vid} entered Protected Marine Area (Arabian Sea EEZ). "
                                       f"Unauthorized activity suspected. Flag: {row.get('flag','?')}.",
                            "time": time.strftime("%H:%M:%S")
                        }
                        alerts.append(a)
                        vessel_alerts[vid].append(a)

                # Track AIS presence for gap detection
                self.ais_gap_tracker[vid] = now

        # ═══════════════════════════════════════════════════
        # 2. SHIP-TO-SHIP RENDEZVOUS DETECTION
        # ═══════════════════════════════════════════════════
        all_ais = ais_data if ais_data else []
        for i in range(len(all_ais)):
            for j in range(i + 1, len(all_ais)):
                a_ship = all_ais[i]
                b_ship = all_ais[j]
                dist = math.hypot(a_ship["lat"] - b_ship["lat"], a_ship["lon"] - b_ship["lon"])
                both_slow = a_ship["speed"] < 3 and b_ship["speed"] < 3
                if dist < RENDEZVOUS_THRESHOLD_DEG and both_slow:
                    key = f"REND_{a_ship['v_id']}_{b_ship['v_id']}"
                    if self._dedup_alert(key):
                        mid_lat = (a_ship["lat"] + b_ship["lat"]) / 2
                        mid_lon = (a_ship["lon"] + b_ship["lon"]) / 2
                        dist_km = dist * 111
                        a = {
                            "type": "RENDEZVOUS",
                            "severity": "critical",
                            "v_id": f"{a_ship['v_id']} ↔ {b_ship['v_id']}",
                            "lat": mid_lat, "lon": mid_lon,
                            "message": f"🔴 Ship-to-ship meeting detected: {a_ship['v_id']} ({a_ship.get('v_type','?')}) "
                                       f"and {b_ship['v_id']} ({b_ship.get('v_type','?')}) stopped within "
                                       f"{dist_km:.1f} km. Possible smuggling or cargo transfer.",
                            "time": time.strftime("%H:%M:%S")
                        }
                        alerts.append(a)
                        vessel_alerts.setdefault(a_ship["v_id"], []).append(a)
                        vessel_alerts.setdefault(b_ship["v_id"], []).append(a)

        # ═══════════════════════════════════════════════════
        # 3. DARK VESSEL DETECTION (SAR vs AIS correlation)
        # ═══════════════════════════════════════════════════
        for idx, sar in enumerate(sar_data):
            min_dist = float('inf')
            for ais in (ais_data or []):
                dist = math.hypot(sar["lat"] - ais["lat"], sar["lon"] - ais["lon"])
                if dist < min_dist:
                    min_dist = dist

            if min_dist > 0.05:
                dark_id = f"DARK_SAR_{idx}"
                key = f"DARK_{idx}"
                if self._dedup_alert(key):
                    a = {
                        "type": "DARK_VESSEL",
                        "severity": "critical",
                        "v_id": dark_id,
                        "lat": sar["lat"], "lon": sar["lon"],
                        "message": f"👻 Unidentified vessel detected by SAR at ({sar['lat']:.2f}°N, {sar['lon']:.2f}°E). "
                                   f"No AIS signal — {sar.get('size_estimate', 'unknown')} size contact. "
                                   f"Possible dark fleet operator.",
                        "time": time.strftime("%H:%M:%S")
                    }
                    alerts.append(a)

                tracked_vessels.append({
                    "v_id": dark_id,
                    "lat": sar["lat"], "lon": sar["lon"],
                    "speed": 0, "heading": 0,
                    "v_type": "Unknown", "flag": "??",
                    "is_dark": True, "risk_score": 75,
                    "status": "suspicious"
                })

        # ═══════════════════════════════════════════════════
        # 4. ROUTE DEVIATION DETECTION
        # ═══════════════════════════════════════════════════
        for ais in (ais_data or []):
            vid = ais["v_id"]
            lane = ais.get("assigned_lane", "")
            if lane and lane in SHIPPING_LANES:
                dev_dist = self._min_dist_to_lane(ais["lat"], ais["lon"], lane)
                if dev_dist is not None and dev_dist > ROUTE_DEVIATION_THRESHOLD:
                    key = f"ROUTEDEV_{vid}"
                    if self._dedup_alert(key):
                        vessel_alerts.setdefault(vid, [])
                        a = {
                            "type": "ROUTE_DEVIATION",
                            "severity": "high",
                            "v_id": vid,
                            "lat": ais["lat"], "lon": ais["lon"],
                            "message": f"⚠️ {vid} has deviated {dev_dist*111:.0f} km from assigned lane '{lane}'. "
                                       f"Possible evasion or unauthorized detour. Current heading: {ais['heading']:.0f}°.",
                            "time": time.strftime("%H:%M:%S")
                        }
                        alerts.append(a)
                        vessel_alerts[vid].append(a)

        # ═══════════════════════════════════════════════════
        # 5. ILLEGAL FISHING PATTERN DETECTION
        # ═══════════════════════════════════════════════════
        for ais in (ais_data or []):
            vid = ais["v_id"]
            history = ais.get("history", [])
            if self._detect_fishing_pattern(history):
                key = f"FISHPAT_{vid}"
                if self._dedup_alert(key):
                    vessel_alerts.setdefault(vid, [])
                    a = {
                        "type": "FISHING_PATTERN",
                        "severity": "high",
                        "v_id": vid,
                        "lat": ais["lat"], "lon": ais["lon"],
                        "message": f"🎣 {vid} exhibiting zig-zag trawling pattern at low speed "
                                   f"({ais['speed']:.1f} kn). Possible illegal fishing operation.",
                        "time": time.strftime("%H:%M:%S")
                    }
                    alerts.append(a)
                    vessel_alerts[vid].append(a)

        # ═══════════════════════════════════════════════════
        # 6. SMUGGLING PATTERN DETECTION (composite heuristic)
        # ═══════════════════════════════════════════════════
        for ais in (ais_data or []):
            vid = ais["v_id"]
            state = ais.get("state", "")
            flag = ais.get("flag", "")
            # Heuristic: unknown flag + stopped + outside normal lanes
            lane = ais.get("assigned_lane", "")
            has_lane = lane and lane in SHIPPING_LANES
            near_lane = False
            if has_lane:
                d = self._min_dist_to_lane(ais["lat"], ais["lon"], lane)
                near_lane = d is not None and d < 1.0

            if (flag in ("??", "UNKNOWN") and ais["speed"] < 3 and not near_lane):
                key = f"SMUG_{vid}"
                if self._dedup_alert(key):
                    vessel_alerts.setdefault(vid, [])
                    a = {
                        "type": "SMUGGLING_PATTERN",
                        "severity": "critical",
                        "v_id": vid,
                        "lat": ais["lat"], "lon": ais["lon"],
                        "message": f"🔴 {vid} matches smuggling profile: unregistered flag, stopped away from "
                                   f"known shipping lanes at ({ais['lat']:.2f}°N, {ais['lon']:.2f}°E). "
                                   f"Recommend immediate investigation.",
                        "time": time.strftime("%H:%M:%S")
                    }
                    alerts.append(a)
                    vessel_alerts[vid].append(a)

        # ═══════════════════════════════════════════════════
        # 7. AIS SIGNAL ANOMALY (intermittent broadcast)
        # ═══════════════════════════════════════════════════
        for ais in (ais_data or []):
            vid = ais["v_id"]
            if ais.get("state") == "ais_intermittent":
                key = f"AISGAP_{vid}"
                if self._dedup_alert(key):
                    vessel_alerts.setdefault(vid, [])
                    a = {
                        "type": "AIS_ANOMALY",
                        "severity": "high",
                        "v_id": vid,
                        "lat": ais["lat"], "lon": ais["lon"],
                        "message": f"📡 {vid} showing intermittent AIS signal. Possible AIS spoofing or "
                                   f"deliberate signal manipulation. Flag: {ais.get('flag','?')}.",
                        "time": time.strftime("%H:%M:%S")
                    }
                    alerts.append(a)
                    vessel_alerts[vid].append(a)

        # ═══════════════════════════════════════════════════
        # BUILD TRACKED VESSEL LIST WITH RISK SCORES
        # ═══════════════════════════════════════════════════
        for ais in (ais_data or []):
            vid = ais["v_id"]
            v_alerts = vessel_alerts.get(vid, [])
            risk = self._risk_score(ais, v_alerts)
            status = "suspicious" if risk >= 30 else "normal"
            tracked_vessels.append({
                "v_id": vid,
                "lat": ais["lat"], "lon": ais["lon"],
                "speed": ais["speed"],
                "heading": ais["heading"],
                "v_type": ais.get("v_type", "Unknown"),
                "flag": ais.get("flag", "??"),
                "mmsi": ais.get("mmsi", ""),
                "is_dark": False,
                "risk_score": risk,
                "status": status
            })

        # ═══════════════════════════════════════════════════
        # SEA-ONLY FILTERING (FINAL OUTPUT PROTECTION)
        # ═══════════════════════════════════════════════════
        alerts = [a for a in alerts if not is_land(a["lat"], a["lon"])]
        tracked_vessels = [v for v in tracked_vessels if not is_land(v["lat"], v["lon"])]

        # Update summary based on filtered data
        total = len(tracked_vessels)
        suspicious = sum(1 for v in tracked_vessels if v["status"] == "suspicious")
        normal = total - suspicious
        dark = sum(1 for v in tracked_vessels if v["is_dark"])

        summary = {
            "total": total,
            "normal": normal,
            "suspicious": suspicious,
            "dark_vessels": dark,
            "active_alerts": len(alerts)
        }

        return {"alerts": alerts, "tracked": tracked_vessels, "summary": summary}

    def _empty_summary(self):
        return {"total": 0, "normal": 0, "suspicious": 0, "dark_vessels": 0, "active_alerts": 0}
