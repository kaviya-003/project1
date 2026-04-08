# ⚓ Maritime Domain Awareness (MDA) — Indian Ocean Command Center

A high-fidelity maritime surveillance system for the Indian Ocean EEZ, featuring real-time vessel tracking, AI-driven anomaly detection, and a premium interactive command dashboard.

![System Preview](https://img.shields.io/badge/Status-Active-success?style=for-the-badge&logo=fastapi)
![Tech Stack](https://img.shields.io/badge/Stack-FastAPI%20|%20Scikit--Learn%20|%20Leaflet-blue?style=for-the-badge)

## 🌟 Overview

The **Indian Ocean MDA Command Center** is designed to provide actionable intelligence for maritime security operations. It integrates synthetic AIS (Automatic Identification System) feeds with simulated SAR (Synthetic Aperture Radar) data to identify threats that would otherwise remain hidden.

### Key Capabilities:
- **Real-Time Simulation**: Models dozens of vessels including cargo ships, tankers, fishing boats, and naval patrols.
- **Anomaly Detection Engine**:
    - **IUU Fishing**: Detects zig-zag trawling patterns in restricted marine zones.
    - **Ship-to-Ship Rendezvous**: Identifies suspicious mid-ocean meetings (potential smuggling/cargo transfer).
    - **Dark Vessel Discovery**: Correlates SAR detections with AIS signals to find "ghost" ships operating with their transponders off.
    - **Route Deviation**: Alerts operators when vessels stray significantly from established shipping lanes.
- **Interactive Command Dashboard**: A high-performance Leaflet-based UI with live alert feeds, fleet statistics, and risk scoring.

## 🚀 Getting Started

### Prerequisites
- Python 3.9+
- Modern Web Browser (Chrome/Edge/Firefox)

### Installation
1. Clone the repository to your local machine.
2. Install the required dependencies:
   ```bash
   pip install -r requirements.txt
   ```

### Running the System
Start the Maritime Command Center:
```bash
python server.py
```
Once the server is running, navigate to:
**`http://localhost:8000`**

## 🏗️ Architecture

- **`server.py`**: The central hub. A FastAPI implementation that handles static file serving and real-time WebSocket communication.
- **`simulator.py`**: The "World Engine". Simulates physical movement, vessel roles, and sensor artifacts (AIS noise, SAR detections).
- **`ml_engine.py`**: The "Intelligence Layer". Combines Scikit-learn's `IsolationForest` with expert heuristic rules to calculate risk scores for every vessel.
- **`static/`**: The frontend dashboard.
    - `app.js`: Manages the Leaflet map state and real-time data flow.
    - `style.css`: A premium dark-mode design system with high-contrast UI elements.

## 🚨 Alert Types

| Type | Severity | Description |
| :--- | :--- | :--- |
| **DARK_VESSEL** | `CRITICAL` | SAR detection confirmed without supporting AIS signal. |
| **EEZ_VIOLATION** | `CRITICAL` | Unauthorized vessel entered a restricted marine zone. |
| **RENDEZVOUS** | `CRITICAL` | Two or more vessels stopped in close proximity in open water. |
| **FISHING_PATTERN** | `HIGH` | Vessel exhibiting characteristic zig-zag trawling behavior. |
| **ROUTE_DEVIATION** | `HIGH` | Significant departure from assigned shipping corridor. |

---
*Developed for Maritime Security & Domain Awareness Research.*
