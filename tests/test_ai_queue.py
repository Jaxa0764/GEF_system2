from datetime import timedelta

from sqlalchemy import select

from gef.config import settings
from gef.db import new_session
from gef.models import QueueState, utcnow


def test_ai_camera_queue_requires_a_secret_and_maps_thresholds(client, station, monkeypatch):
    payload = {
        "station_id": station["id"],
        "camera_id": "hicamera_test",
        "category": "fuel",
        "cars": 3,
        "captured_at": utcnow().isoformat(),
    }
    endpoint = "/api/ai/queue"

    monkeypatch.delenv("GEF_CAMERA_API_KEY", raising=False)
    settings.cache_clear()
    response = client.post(endpoint, json=payload, headers={"X-GEF-Camera-Key": "not-a-real-key"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "CAMERA_INGEST_UNCONFIGURED"

    camera_key = "test-camera-key-with-at-least-32-characters"
    monkeypatch.setenv("GEF_CAMERA_API_KEY", camera_key)
    monkeypatch.setenv("GEF_QUEUE_FRESH_SECONDS", "75")
    settings.cache_clear()

    denied = client.post(endpoint, json=payload, headers={"X-GEF-Camera-Key": "wrong"})
    assert denied.status_code == 401
    assert denied.json()["error"]["code"] == "CAMERA_UNAUTHORIZED"

    for cars, expected in ((3, "green"), (6, "yellow"), (9, "red")):
        payload["cars"] = cars
        payload["captured_at"] = utcnow().isoformat()
        response = client.post(endpoint, json=payload, headers={"X-GEF-Camera-Key": camera_key})
        assert response.status_code == 200, response.text
        assert response.json()["cars"] == cars
        assert response.json()["status"] == expected

    monkeypatch.setenv("GEF_QUEUE_GREEN_MAX", "2")
    monkeypatch.setenv("GEF_QUEUE_YELLOW_MAX", "5")
    settings.cache_clear()
    payload["cars"] = 3
    payload["captured_at"] = utcnow().isoformat()
    custom = client.post(endpoint, json=payload, headers={"X-GEF-Camera-Key": camera_key})
    assert custom.status_code == 200
    assert custom.json()["status"] == "yellow"

    # A single station/camera/category row is updated instead of duplicated.
    with new_session() as db:
        rows = db.scalars(select(QueueState).where(
            QueueState.station_id == station["id"],
            QueueState.camera_id == "hicamera_test",
            QueueState.category == "fuel",
        )).all()
        assert len(rows) == 1
        rows[0].received_at = utcnow() - timedelta(seconds=100)
        db.commit()

    public = client.get("/api/stations?category=fuel").json()
    item = next(row for row in public["items"] if row["id"] == station["id"])
    assert item["queue"]["fuel"]["status"] == "unknown"
    assert item["queue"]["fuel"]["stale"] is True
    assert item["queue"]["fuel"]["cars"] is None
    map_item = next(row for row in public["map_items"] if row["id"] == station["id"])
    assert map_item["queue"]["fuel"]["status"] == "unknown"


def test_ai_camera_queue_requires_timezone_and_station_category(client, station, monkeypatch):
    camera_key = "another-test-camera-key-with-32-characters"
    monkeypatch.setenv("GEF_CAMERA_API_KEY", camera_key)
    settings.cache_clear()

    payload = {
        "station_id": station["id"],
        "camera_id": "hicamera_test",
        "category": "fuel",
        "cars": 1,
        "captured_at": "2026-12-12T13:40:00",
    }
    no_timezone = client.post("/api/ai/queue", json=payload, headers={"X-GEF-Camera-Key": camera_key})
    assert no_timezone.status_code == 422

    payload["captured_at"] = utcnow().isoformat()
    payload["category"] = "metan"
    wrong_category = client.post("/api/ai/queue", json=payload, headers={"X-GEF-Camera-Key": camera_key})
    assert wrong_category.status_code == 422
    assert wrong_category.json()["error"]["code"] == "CATEGORY_NOT_OFFERED"
