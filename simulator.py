import time
import math
import random
from shapely.geometry import Point, Polygon, MultiPolygon

# India's approximate EEZ polygon (simplified)
INDIA_EEZ = [
    (6.0, 72.0), (6.0, 80.0), (8.0, 82.0), (10.0, 84.0),
    (13.0, 84.0), (15.0, 82.0), (18.0, 85.0), (20.0, 88.0),
    (21.5, 89.0), (21.5, 87.0), (20.0, 72.0), (22.0, 69.0),
    (23.0, 68.0), (22.5, 66.0), (20.0, 65.0), (16.0, 66.0),
    (12.0, 69.0), (8.0, 72.0), (6.0, 72.0)
]

# Protected marine area (restricted fishing zone — Arabian Sea)
RESTRICTED_ZONE = {
    "lat_min": 14.0, "lat_max": 18.0,
    "lon_min": 68.0, "lon_max": 72.0
}

# --- Land Boundaries (to exclude vessels from land) ---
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


# Known shipping lanes (simplified as waypoint sequences)
SHIPPING_LANES = {
    "Mumbai-Colombo": [(18.9, 72.8), (15.0, 73.5), (10.0, 76.0), (7.0, 79.8)],
    "Chennai-Singapore": [(13.0, 80.3), (10.0, 82.0), (7.0, 85.0), (5.0, 90.0)],
    "Kochi-Gulf": [(9.9, 76.2), (12.0, 72.0), (16.0, 68.0), (22.0, 60.0)],
}


class Vessel:
    def __init__(self, v_id, lat, lon, heading, speed, v_type, mmsi, flag,
                 is_dark=False, role="normal", assigned_lane=None):
        self.v_id = v_id
        self.lat = lat
        self.lon = lon
        self.heading = heading
        self.speed = speed
        self.base_speed = speed  # store original cruise speed
        self.v_type = v_type
        self.mmsi = mmsi
        self.flag = flag
        self.is_dark = is_dark
        self.role = role
        self.state = "transit"
        self.dark_since = None

        # Route tracking
        self.assigned_lane = assigned_lane  # name of expected lane
        self.waypoints = []
        self.wp_index = 0
        self.history = []  # recent lat/lon

        if assigned_lane and assigned_lane in SHIPPING_LANES:
            self.waypoints = SHIPPING_LANES[assigned_lane]

    def _record_history(self):
        self.history.append((self.lat, self.lon, self.speed, time.time()))
        if len(self.history) > 60:
            self.history.pop(0)

    def update(self, dt_seconds):
        self._record_history()

        if self.role == "normal":
            if self.waypoints and self.wp_index < len(self.waypoints):
                # Follow lane waypoints
                wlat, wlon = self.waypoints[self.wp_index]
                dist = math.hypot(wlat - self.lat, wlon - self.lon)
                if dist < 0.15:
                    self.wp_index += 1
                else:
                    self.heading = math.degrees(math.atan2(wlon - self.lon, wlat - self.lat))
                    self.heading += random.uniform(-1, 1)
            else:
                self.heading += random.uniform(-1.5, 1.5)

            self.speed += random.uniform(-0.3, 0.3)
            self.speed = max(4, min(self.speed, 22))

        elif self.role == "poacher":
            target_lat, target_lon = 16.0, 70.0
            angle = math.degrees(math.atan2(target_lon - self.lon, target_lat - self.lat))
            self.heading = angle + random.uniform(-3, 3)
            if (RESTRICTED_ZONE["lat_min"] <= self.lat <= RESTRICTED_ZONE["lat_max"] and
                RESTRICTED_ZONE["lon_min"] <= self.lon <= RESTRICTED_ZONE["lon_max"]):
                # Zig-zag fishing pattern
                self.heading += random.uniform(-50, 50)
                self.speed = 2.5 + random.uniform(-0.5, 0.5)
                if not self.is_dark:
                    self.is_dark = True
                    self.dark_since = time.time()
                self.state = "fishing_illegal"
            else:
                self.state = "approaching"

        elif self.role == "rendezvous_a":
            target_lat, target_lon = 10.5, 76.0
            dist = math.hypot(target_lat - self.lat, target_lon - self.lon)
            if dist > 0.12:
                self.heading = math.degrees(math.atan2(target_lon - self.lon, target_lat - self.lat))
            else:
                self.speed = max(0, self.speed - 0.8)
                self.state = "rendezvous"

        elif self.role == "rendezvous_b":
            target_lat, target_lon = 10.5, 76.0
            dist = math.hypot(target_lat - self.lat, target_lon - self.lon)
            if dist > 0.12:
                self.heading = math.degrees(math.atan2(target_lon - self.lon, target_lat - self.lat))
            else:
                self.speed = max(0, self.speed - 0.6)
                self.state = "rendezvous"

        elif self.role == "dark_smuggler":
            self.is_dark = True
            if self.dark_since is None:
                self.dark_since = time.time()
            self.heading += random.uniform(-2, 2)
            self.speed = 14 + random.uniform(-1, 1)
            self.state = "dark_transit"

        elif self.role == "route_deviator":
            # Follow normal lane initially, then deviate dramatically
            if len(self.history) < 20:
                # Follow lane normally first
                if self.waypoints and self.wp_index < len(self.waypoints):
                    wlat, wlon = self.waypoints[self.wp_index]
                    dist = math.hypot(wlat - self.lat, wlon - self.lon)
                    if dist < 0.15:
                        self.wp_index += 1
                    else:
                        self.heading = math.degrees(math.atan2(wlon - self.lon, wlat - self.lat))
                self.state = "transit"
            else:
                # Deviate sharply towards a suspicious location
                dev_target = (8.0, 72.0)  # heading away from lane
                angle = math.degrees(math.atan2(dev_target[1] - self.lon, dev_target[0] - self.lat))
                self.heading = angle + random.uniform(-5, 5)
                self.speed = 16  # speeding
                self.state = "deviating"

        elif self.role == "trawler_illegal":
            # Slow zig-zag trawling pattern inside EEZ but outside restricted zone
            self.heading += random.uniform(-30, 30)
            # Periodic speed changes (drag nets)
            if random.random() < 0.1:
                self.speed = random.uniform(1, 3)
            else:
                self.speed = random.uniform(3, 5)
            self.state = "fishing_suspicious"

        elif self.role == "ais_spoofer":
            # Vessel that intermittently toggles AIS
            if random.random() < 0.03:
                self.is_dark = not self.is_dark
                if self.is_dark and self.dark_since is None:
                    self.dark_since = time.time()
            self.heading += random.uniform(-4, 4)
            self.speed = 11 + random.uniform(-2, 2)
            self.state = "ais_intermittent" if self.is_dark else "transit"

        # --- Movement & Boundary Check ---
        speed_deg_s = self.speed * 0.00045
        rad = math.radians(self.heading)
        
        next_lat = self.lat + speed_deg_s * math.cos(rad)
        next_lon = self.lon + speed_deg_s * math.sin(rad)

        if is_land(next_lat, next_lon):
            # COLLISION: Reverse course or stop
            self.heading = (self.heading + 180) % 360
            self.speed = max(1.0, self.speed * 0.5)  # slow down on "impact"
            # Don't update position this tick, just turn around
        else:
            self.lat = next_lat
            self.lon = next_lon

        return {
            "v_id": self.v_id,
            "lat": round(self.lat, 5),
            "lon": round(self.lon, 5),
            "heading": round(self.heading % 360, 1),
            "speed": round(self.speed, 1),
            "base_speed": round(self.base_speed, 1),
            "v_type": self.v_type,
            "mmsi": self.mmsi,
            "flag": self.flag,
            "is_dark": self.is_dark,
            "state": self.state,
            "role": self.role,
            "assigned_lane": self.assigned_lane or "",
            "history": [(round(h[0],4), round(h[1],4)) for h in self.history[-20:]],
            "timestamp": time.time()
        }


FLAGS = ["IN", "LK", "PK", "MM", "BD", "AE", "OM", "IR", "CN", "KR"]

VESSEL_DEFS_NORMAL = [
    # (name, type, lane, base_lat, base_lon, speed, flag)
    ("MV Sagar", "Cargo", "Mumbai-Colombo", 18.5, 73.0, 13, "IN"),
    ("MV Ocean Star", "Cargo", "Chennai-Singapore", 13.2, 80.5, 14, "SG"),
    ("MV Krishna", "Cargo", "Mumbai-Colombo", 16.0, 73.0, 12, "IN"),
    ("MV Bharat", "Cargo", "Kochi-Gulf", 10.0, 76.0, 11, "IN"),
    ("MV Narmada", "Cargo", "Chennai-Singapore", 12.5, 81.0, 15, "KR"),
    ("MV Ganga", "Cargo", None, 20.0, 70.0, 12, "IN"),
    ("MV Indus", "Cargo", None, 19.0, 67.0, 10, "PK"),
    ("MV Coral", "Cargo", None, 8.0, 77.0, 13, "LK"),
    ("MV Horizon", "Cargo", "Kochi-Gulf", 10.5, 75.0, 14, "AE"),
    ("MV Tidal Wave", "Cargo", None, 7.5, 82.0, 11, "CN"),
]

VESSEL_DEFS_FISHING = [
    ("FV Blue Marlin", "Fishing", 12.0, 74.0, 7, "IN"),
    ("FV Sea Hawk", "Fishing", 10.5, 76.5, 6, "IN"),
    ("FV Dolphin", "Fishing", 9.0, 78.0, 8, "IN"),
    ("FV Matsya", "Fishing", 15.0, 73.0, 7, "IN"),
    ("FV Pearl", "Fishing", 11.0, 80.0, 6, "LK"),
    ("FV Konkan Queen", "Fishing", 17.0, 72.0, 7, "IN"),
    ("FV Malabar Star", "Fishing", 11.5, 75.5, 8, "IN"),
    ("FV Coromandel", "Fishing", 13.5, 80.5, 6, "IN"),
]

VESSEL_DEFS_TANKER = [
    ("MT Petro Gulf", "Tanker", "Kochi-Gulf", 12.0, 72.0, 10, "AE"),
    ("MT Arabian Star", "Tanker", None, 18.0, 68.0, 9, "OM"),
    ("MT Crude Runner", "Tanker", None, 20.0, 66.0, 11, "IR"),
]

VESSEL_DEFS_PATROL = [
    ("ICG Vikram", "Patrol", 15.0, 73.0, 18, "IN"),
    ("INS Sunayna", "Patrol", 10.0, 76.0, 20, "IN"),
]


class Simulator:
    def __init__(self):
        self.vessels = []
        self.tick = 0

        # Normal cargo (with assigned shipping lanes)
        for name, vtype, lane, lat, lon, spd, fl in VESSEL_DEFS_NORMAL:
            self.vessels.append(Vessel(
                name, lat + random.uniform(-0.5, 0.5), lon + random.uniform(-0.5, 0.5),
                random.uniform(0, 360), spd + random.uniform(-1, 1), vtype,
                f"4{random.randint(10,99)}{random.randint(100000,999999)}", fl,
                assigned_lane=lane
            ))

        # Normal fishing
        for name, vtype, lat, lon, spd, fl in VESSEL_DEFS_FISHING:
            self.vessels.append(Vessel(
                name, lat + random.uniform(-0.3, 0.3), lon + random.uniform(-0.3, 0.3),
                random.uniform(0, 360), spd + random.uniform(-0.5, 0.5), vtype,
                f"4{random.randint(10,99)}{random.randint(100000,999999)}", fl
            ))

        # Normal tankers
        for name, vtype, lane, lat, lon, spd, fl in VESSEL_DEFS_TANKER:
            self.vessels.append(Vessel(
                name, lat, lon, random.uniform(180, 270), spd, vtype,
                f"4{random.randint(10,99)}{random.randint(100000,999999)}", fl,
                assigned_lane=lane
            ))

        # Patrol vessels
        for name, vtype, lat, lon, spd, fl in VESSEL_DEFS_PATROL:
            self.vessels.append(Vessel(
                name, lat, lon, random.uniform(0, 360), spd, vtype,
                f"419{random.randint(100000,999999)}", fl
            ))

        # ====== ANOMALOUS VESSELS ======

        # 1. Poacher — enters restricted zone and goes dark
        self.vessels.append(Vessel(
            "FV Shadow Net", 13.0, 66.0, 60, 9, "Fishing",
            "UNKNOWN", "??", role="poacher"
        ))

        # 2. Rendezvous pair — two ships meet mid-ocean
        self.vessels.append(Vessel(
            "MV Ghost Carrier", 9.0, 73.0, 30, 14, "Cargo",
            "UNKNOWN", "CN", role="rendezvous_a"
        ))
        self.vessels.append(Vessel(
            "FV Midnight Runner", 12.0, 79.0, 220, 11, "Fishing",
            "UNKNOWN", "MM", role="rendezvous_b"
        ))

        # 3. Dark smuggler — never broadcasts AIS
        self.vessels.append(Vessel(
            "DARK_001", 7.5, 80.0, 315, 15, "Unknown",
            "UNKNOWN", "??", is_dark=True, role="dark_smuggler"
        ))

        # 4. Route deviator — leaves lane unexpectedly
        self.vessels.append(Vessel(
            "MV Phantom Drift", 13.0, 80.5, 180, 13, "Cargo",
            f"4{random.randint(10,99)}{random.randint(100000,999999)}", "KR",
            role="route_deviator", assigned_lane="Chennai-Singapore"
        ))

        # 5. Illegal trawler — suspicious fishing pattern in EEZ
        self.vessels.append(Vessel(
            "FV Night Trawler", 11.0, 73.0, 90, 4, "Fishing",
            "UNKNOWN", "??", role="trawler_illegal"
        ))

        # 6. AIS spoofer — intermittent AIS signal
        self.vessels.append(Vessel(
            "MV Flickering ID", 17.0, 78.0, 200, 11, "Cargo",
            f"4{random.randint(10,99)}{random.randint(100000,999999)}", "IR",
            role="ais_spoofer"
        ))

    def get_snapshot(self):
        self.tick += 1
        ais_data = []
        sar_data = []
        all_positions = []

        for v in self.vessels:
            data = v.update(1)

            # SAR always detects physical presence (with noise)
            sar_data.append({
                "lat": data["lat"] + random.uniform(-0.002, 0.002),
                "lon": data["lon"] + random.uniform(-0.002, 0.002),
                "size_estimate": random.choice(["small", "medium", "large"]),
                "timestamp": data["timestamp"]
            })

            # AIS only if not dark
            if not data["is_dark"]:
                ais_data.append(data)

            all_positions.append(data)

        return {
            "ais": ais_data,
            "sar": sar_data,
            "all": all_positions,
            "tick": self.tick
        }
