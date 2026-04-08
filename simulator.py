import time
import math
import random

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

class Vessel:
    def __init__(self, v_id, lat, lon, heading, speed, v_type, mmsi, flag, is_dark=False, role="normal"):
        self.v_id = v_id
        self.lat = lat
        self.lon = lon
        self.heading = heading
        self.speed = speed
        self.v_type = v_type
        self.mmsi = mmsi
        self.flag = flag
        self.is_dark = is_dark
        self.role = role
        self.state = "transit"
        self.dark_since = None

    def update(self, dt_seconds):
        if self.role == "normal":
            self.heading += random.uniform(-1.5, 1.5)
            self.speed += random.uniform(-0.3, 0.3)
            self.speed = max(4, min(self.speed, 22))

        elif self.role == "poacher":
            target_lat, target_lon = 16.0, 70.0
            angle = math.degrees(math.atan2(target_lon - self.lon, target_lat - self.lat))
            self.heading = angle + random.uniform(-3, 3)
            if (RESTRICTED_ZONE["lat_min"] <= self.lat <= RESTRICTED_ZONE["lat_max"] and
                RESTRICTED_ZONE["lon_min"] <= self.lon <= RESTRICTED_ZONE["lon_max"]):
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
                angle = math.degrees(math.atan2(target_lon - self.lon, target_lat - self.lat))
                self.heading = angle
            else:
                self.speed = max(0, self.speed - 0.8)
                self.state = "rendezvous"

        elif self.role == "rendezvous_b":
            target_lat, target_lon = 10.5, 76.0
            dist = math.hypot(target_lat - self.lat, target_lon - self.lon)
            if dist > 0.12:
                angle = math.degrees(math.atan2(target_lon - self.lon, target_lat - self.lat))
                self.heading = angle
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

        # Move the vessel
        speed_deg_s = self.speed * 0.00045
        rad = math.radians(self.heading)
        self.lat += speed_deg_s * math.cos(rad)
        self.lon += speed_deg_s * math.sin(rad)

        return {
            "v_id": self.v_id,
            "lat": round(self.lat, 5),
            "lon": round(self.lon, 5),
            "heading": round(self.heading % 360, 1),
            "speed": round(self.speed, 1),
            "v_type": self.v_type,
            "mmsi": self.mmsi,
            "flag": self.flag,
            "is_dark": self.is_dark,
            "state": self.state,
            "timestamp": time.time()
        }


FLAGS = ["IN", "LK", "PK", "MM", "BD", "AE", "OM", "IR", "CN", "KR"]
NAMES_CARGO = ["MV Sagar", "MV Ocean Star", "MV Krishna", "MV Bharat", "MV Narmada",
               "MV Ganga", "MV Indus", "MV Coral", "MV Horizon", "MV Tidal Wave"]
NAMES_FISHING = ["FV Blue Marlin", "FV Sea Hawk", "FV Dolphin", "FV Matsya", "FV Pearl",
                 "FV Konkan Queen", "FV Malabar Star", "FV Coromandel"]
NAMES_TANKER = ["MT Petro Gulf", "MT Arabian Star", "MT Crude Runner"]
NAMES_PATROL = ["ICG Vikram", "INS Sunayna"]


class Simulator:
    def __init__(self):
        self.vessels = []
        self.tick = 0

        # Normal cargo ships (Indian Ocean shipping lanes)
        for i in range(10):
            lat = random.uniform(6, 22)
            lon = random.uniform(66, 90)
            self.vessels.append(Vessel(
                NAMES_CARGO[i] if i < len(NAMES_CARGO) else f"CARGO_{i+1}",
                lat, lon, random.uniform(0, 360),
                12 + random.uniform(-2, 3), "Cargo",
                f"4{random.randint(10,99)}{random.randint(100000,999999)}",
                random.choice(FLAGS)
            ))

        # Normal fishing vessels
        for i in range(8):
            lat = random.uniform(8, 18)
            lon = random.uniform(70, 85)
            self.vessels.append(Vessel(
                NAMES_FISHING[i] if i < len(NAMES_FISHING) else f"FISHING_{i+1}",
                lat, lon, random.uniform(0, 360),
                6 + random.uniform(-1, 2), "Fishing",
                f"4{random.randint(10,99)}{random.randint(100000,999999)}",
                "IN"
            ))

        # Normal tankers
        for i in range(3):
            lat = random.uniform(10, 20)
            lon = random.uniform(66, 75)
            self.vessels.append(Vessel(
                NAMES_TANKER[i],
                lat, lon, random.uniform(180, 270),
                10 + random.uniform(-1, 1), "Tanker",
                f"4{random.randint(10,99)}{random.randint(100000,999999)}",
                random.choice(["AE", "OM", "IN"])
            ))

        # Patrol vessels
        for i in range(2):
            lat = random.uniform(10, 18)
            lon = random.uniform(70, 78)
            self.vessels.append(Vessel(
                NAMES_PATROL[i],
                lat, lon, random.uniform(0, 360),
                18 + random.uniform(-2, 2), "Patrol",
                f"419{random.randint(100000,999999)}",
                "IN"
            ))

        # === ANOMALOUS VESSELS ===
        # Poacher — will enter restricted zone and go dark
        self.vessels.append(Vessel(
            "FV Shadow Net", 13.0, 66.0, 60, 9, "Fishing",
            "UNKNOWN", "??", role="poacher"
        ))

        # Rendezvous pair — two ships will meet mid-ocean
        self.vessels.append(Vessel(
            "MV Ghost Carrier", 9.0, 73.0, 30, 14, "Cargo",
            "UNKNOWN", "CN", role="rendezvous_a"
        ))
        self.vessels.append(Vessel(
            "FV Midnight Runner", 12.0, 79.0, 220, 11, "Fishing",
            "UNKNOWN", "MM", role="rendezvous_b"
        ))

        # Dark smuggler — never broadcasts AIS
        self.vessels.append(Vessel(
            "DARK_001", 7.5, 80.0, 315, 15, "Unknown",
            "UNKNOWN", "??", is_dark=True, role="dark_smuggler"
        ))

    def get_snapshot(self):
        self.tick += 1
        ais_data = []
        sar_data = []
        all_positions = []

        for v in self.vessels:
            data = v.update(1)

            # SAR always detects physical presence (with slight noise)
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
