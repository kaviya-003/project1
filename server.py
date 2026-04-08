from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import uvicorn
import asyncio
from simulator import Simulator
from ml_engine import MLEngine
import json
import os

app = FastAPI(title="Maritime Domain Awareness — Indian Ocean Command Center")

os.makedirs("static/css", exist_ok=True)
os.makedirs("static/js", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")

sim = Simulator()
ml = MLEngine()

# Cumulative alert log
all_alerts = []


@app.get("/")
async def root():
    return FileResponse("static/index.html")


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    global all_alerts
    await websocket.accept()
    try:
        while True:
            snapshot = sim.get_snapshot()
            results = ml.detect_anomalies(snapshot["ais"], snapshot["sar"])

            # Accumulate alerts
            if results["alerts"]:
                all_alerts = (results["alerts"] + all_alerts)[:100]

            payload = {
                "tracked": results["tracked"],
                "alerts": all_alerts,
                "summary": results["summary"],
                "tick": snapshot["tick"]
            }

            await websocket.send_text(json.dumps(payload))
            await asyncio.sleep(1)
    except WebSocketDisconnect:
        print("Client disconnected")
    except Exception as e:
        print(f"WS error: {e}")


if __name__ == "__main__":
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=True)
