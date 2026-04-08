import pandas as pd
from sklearn.ensemble import IsolationForest
import math
import time

# India's EEZ restricted fishing zone (Arabian Sea)
RESTRICTED_ZONE = {
    "lat_min": 14.0, "lat_max": 18.0,
    "lon_min": 68.0, "lon_max": 72.0
}

RENDEZVOUS_THRESHOLD_DEG = 0.15  # ~16 km


class MLEngine:
    def __init__(self):
        self.model = IsolationForest(contamination=0.08, random_state=42, n_estimators=150)
        # Train on normal speed distribution
        normal_speeds = [12, 11, 13, 14, 10, 15, 9, 8, 16, 7, 11.5, 13.5, 12.2, 10.8, 14.5]
        dummy = pd.DataFrame({"speed": normal_speeds * 5})
        self.model.fit(dummy)

        self.alert_history = {}  # key -> timestamp of first firing
        self.alert_dedup = set()

    def _risk_score(self, vessel, alerts_for_vessel):
        """Calculate a 0-100 risk score for a vessel."""
        score = 0
        if vessel.get("is_dark"):
            score += 40
        if vessel.get("speed", 10) < 2:
            score += 20
        if vessel.get("state") == "fishing_illegal":
            score += 30
        if vessel.get("state") == "rendezvous":
            score += 25
        if vessel.get("flag") in ("??", "UNKNOWN"):
            score += 10
        for a in alerts_for_vessel:
            if a["type"] == "EEZ_VIOLATION":
                score += 15
            if a["type"] == "DARK_VESSEL":
                score += 15
            if a["type"] == "RENDEZVOUS":
                score += 20
        return min(score, 100)

    def _in_restricted_zone(self, lat, lon):
        return (RESTRICTED_ZONE["lat_min"] <= lat <= RESTRICTED_ZONE["lat_max"] and
                RESTRICTED_ZONE["lon_min"] <= lon <= RESTRICTED_ZONE["lon_max"])

    def _dedup_alert(self, key):
        if key in self.alert_dedup:
            return False
        self.alert_dedup.add(key)
        self.alert_history[key] = time.time()
        return True

    def detect_anomalies(self, ais_data, sar_data):
        alerts = []
        tracked_vessels = []

        if not ais_data and not sar_data:
            return {"alerts": [], "tracked": [], "summary": self._empty_summary()}

        vessel_alerts = {}  # v_id -> list of alerts

        # === 1. Kinematic anomaly (speed) ===
        if ais_data:
            df = pd.DataFrame(ais_data)
            preds = self.model.predict(df[["speed"]])
            df["anomaly"] = preds

            for _, row in df.iterrows():
                vid = row["v_id"]
                vessel_alerts.setdefault(vid, [])

                # Suspicious stop
                if row["anomaly"] == -1 and row["speed"] < 2:
                    key = f"STOP_{vid}"
                    if self._dedup_alert(key):
                        a = {
                            "type": "SUSPICIOUS_STOP",
                            "severity": "high",
                            "v_id": vid,
                            "lat": row["lat"], "lon": row["lon"],
                            "message": f"⚠️ {vid} has stopped in open waters ({row['speed']:.1f} kn). Possible rendezvous or cargo transfer.",
                            "time": time.strftime("%H:%M:%S")
                        }
                        alerts.append(a)
                        vessel_alerts[vid].append(a)

                # EEZ / Restricted zone violation
                if self._in_restricted_zone(row["lat"], row["lon"]):
                    key = f"EEZ_{vid}"
                    if self._dedup_alert(key):
                        a = {
                            "type": "EEZ_VIOLATION",
                            "severity": "critical",
                            "v_id": vid,
                            "lat": row["lat"], "lon": row["lon"],
                            "message": f"🚨 {vid} entered Protected Marine Area (Arabian Sea EEZ). Unauthorized fishing suspected.",
                            "time": time.strftime("%H:%M:%S")
                        }
                        alerts.append(a)
                        vessel_alerts[vid].append(a)

        # === 2. Ship-to-ship rendezvous detection ===
        all_ais = ais_data if ais_data else []
        for i in range(len(all_ais)):
            for j in range(i + 1, len(all_ais)):
                a_ship = all_ais[i]
                b_ship = all_ais[j]
                dist = math.hypot(a_ship["lat"] - b_ship["lat"], a_ship["lon"] - b_ship["lon"])
                if dist < RENDEZVOUS_THRESHOLD_DEG and a_ship["speed"] < 3 and b_ship["speed"] < 3:
                    key = f"REND_{a_ship['v_id']}_{b_ship['v_id']}"
                    if self._dedup_alert(key):
                        mid_lat = (a_ship["lat"] + b_ship["lat"]) / 2
                        mid_lon = (a_ship["lon"] + b_ship["lon"]) / 2
                        a = {
                            "type": "RENDEZVOUS",
                            "severity": "critical",
                            "v_id": f"{a_ship['v_id']} ↔ {b_ship['v_id']}",
                            "lat": mid_lat, "lon": mid_lon,
                            "message": f"🔴 Ship-to-ship meeting detected: {a_ship['v_id']} and {b_ship['v_id']} "
                                       f"stopped within {dist*111:.1f} km of each other. Possible smuggling transfer.",
                            "time": time.strftime("%H:%M:%S")
                        }
                        alerts.append(a)
                        vessel_alerts.setdefault(a_ship["v_id"], []).append(a)
                        vessel_alerts.setdefault(b_ship["v_id"], []).append(a)

        # === 3. Dark vessel detection (SAR vs AIS) ===
        dark_count = 0
        for idx, sar in enumerate(sar_data):
            min_dist = float('inf')
            for ais in (ais_data or []):
                dist = math.hypot(sar["lat"] - ais["lat"], sar["lon"] - ais["lon"])
                if dist < min_dist:
                    min_dist = dist

            if min_dist > 0.05:
                dark_count += 1
                dark_id = f"DARK_SAR_{idx}"
                key = f"DARK_{idx}"
                if self._dedup_alert(key):
                    a = {
                        "type": "DARK_VESSEL",
                        "severity": "critical",
                        "v_id": dark_id,
                        "lat": sar["lat"], "lon": sar["lon"],
                        "message": f"👻 Unidentified vessel detected by SAR at ({sar['lat']:.2f}°, {sar['lon']:.2f}°). "
                                   f"No AIS signal — {sar.get('size_estimate', 'unknown')} size contact.",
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

        # === Build tracked vessel list with risk scores ===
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

        # === Summary stats ===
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
