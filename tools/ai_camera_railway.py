#!/usr/bin/env python3
"""Local GEF toy-car detector -> Railway queue JSON sender.

Run from ~/GEF_AI with its virtual environment active. The camera image stays
on this laptop; only the integer car count and timestamp are sent to Railway.
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def load_local_env() -> None:
    """Load a local .env without overwriting environment variables."""
    candidates = [Path.cwd() / ".env", Path.home() / "GEF_AI" / ".env"]
    for path in candidates:
        if not path.is_file():
            continue
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
        break


def required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"[GEF AI] {name} sozlanmagan. ~/GEF_AI/.env faylini tekshiring.")
    return value


def normalize_class(value: str) -> str:
    return value.strip().lower().replace(" ", "_").replace("-", "_")


def post_count(url: str, api_key: str, payload: dict) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-GEF-Request": "1",
            "X-GEF-Camera-Key": api_key,
        },
    )
    try:
        with urlopen(request, timeout=12) as response:
            raw = response.read(4096).decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {"ok": response.status == 200}
    except HTTPError as exc:
        detail = exc.read(1000).decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from None
    except URLError as exc:
        raise RuntimeError(f"Ulanish xatosi: {exc.reason}") from None


def select_roi(cv2, frame, roi_path: Path):
    """Draw a polygon once and save normalized points to roi.json."""
    height, width = frame.shape[:2]
    if roi_path.is_file():
        data = json.loads(roi_path.read_text(encoding="utf-8"))
        points = data.get("points", [])
        if len(points) < 3:
            raise SystemExit(f"[GEF AI] {roi_path} ichida ROI uchun kamida 3 nuqta kerak.")
        polygon = [(round(float(x) * width), round(float(y) * height)) for x, y in points]
        print(f"[GEF AI] Saqlangan ROI yuklandi: {roi_path}")
        return polygon

    points: list[tuple[int, int]] = []
    window = "GEF AI - ROI sozlash"

    def mouse(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            points.append((x, y))

    cv2.namedWindow(window, cv2.WINDOW_NORMAL)
    cv2.setMouseCallback(window, mouse)
    print("[GEF AI] ROI maydonini sichqoncha bilan belgilang.")
    print("[GEF AI] Kamida 3 nuqta bosing, ENTER - saqlash, R - qayta, Q - chiqish.")

    while True:
        view = frame.copy()
        for point in points:
            cv2.circle(view, point, 6, (0, 255, 255), -1)
        if len(points) >= 2:
            import numpy as np
            cv2.polylines(view, [np.asarray(points, dtype=np.int32)], False, (0, 255, 255), 2)
        cv2.putText(view, "Click ROI corners | ENTER save | R reset | Q quit",
                    (18, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 255), 2)
        cv2.imshow(window, view)
        key = cv2.waitKey(20) & 0xFF
        if key in (10, 13) and len(points) >= 3:
            normalized = [[x / width, y / height] for x, y in points]
            roi_path.parent.mkdir(parents=True, exist_ok=True)
            roi_path.write_text(
                json.dumps({"points": normalized}, indent=2),
                encoding="utf-8",
            )
            cv2.destroyWindow(window)
            print(f"[GEF AI] ROI saqlandi: {roi_path}")
            return points
        if key in (ord("r"), ord("R")):
            points.clear()
        if key in (ord("q"), ord("Q"), 27):
            cv2.destroyAllWindows()
            raise SystemExit("[GEF AI] ROI sozlash bekor qilindi.")


def main() -> int:
    load_local_env()

    import cv2
    import numpy as np
    from ultralytics import YOLO

    api_url = os.getenv(
        "GEF_CAMERA_API_URL",
        "https://gefsystem2-production.up.railway.app/api/ai/queue",
    ).strip()
    if not api_url.startswith("https://"):
        raise SystemExit("[GEF AI] API URL HTTPS bo‘lishi shart.")

    api_key = required("GEF_CAMERA_API_KEY")
    station_id = int(required("GEF_STATION_ID"))
    category = os.getenv("GEF_CATEGORY", "fuel").strip().lower()
    if category not in {"fuel", "metan", "propan", "elektr"}:
        raise SystemExit("[GEF AI] GEF_CATEGORY fuel/metan/propan/elektr bo‘lishi kerak.")

    camera_id = os.getenv("GEF_CAMERA_ID", "hicamera_01").strip()
    camera_device = os.getenv("GEF_CAMERA_DEVICE", "/dev/video0").strip()
    model_path = Path(os.getenv(
        "GEF_MODEL",
        str(Path.home() / "GEF_AI/runs/detect/runs/gef_toycar/weights/best.pt"),
    )).expanduser()
    roi_path = Path(os.getenv("GEF_ROI_FILE", str(Path.home() / "GEF_AI/roi.json"))).expanduser()
    interval = max(5, int(os.getenv("GEF_SEND_INTERVAL_SECONDS", "20")))
    confidence = min(0.95, max(0.05, float(os.getenv("GEF_CONF", "0.45"))))
    class_filter = normalize_class(os.getenv("GEF_CLASS_NAME", "").strip())

    if not model_path.is_file():
        raise SystemExit(f"[GEF AI] Model topilmadi: {model_path}")

    print("[GEF AI] Toy-car modeli yuklanmoqda (CPU)...")
    model = YOLO(str(model_path))
    names = model.names
    class_items = names.items() if isinstance(names, dict) else enumerate(names)
    available = {int(i): str(name) for i, name in class_items}
    selected_ids = ({i for i, name in available.items() if normalize_class(name) == class_filter}
                    if class_filter else set(available))
    if not selected_ids:
        print("[GEF AI] Model class nomlari:", available)
        raise SystemExit(
            f"[GEF AI] '{class_filter}' class topilmadi. GEF_CLASS_NAME qiymatini model class nomiga moslang."
        )

    print(f"[GEF AI] HiCamera ochilmoqda: {camera_device}")
    cap = cv2.VideoCapture(camera_device, cv2.CAP_V4L2)
    if not cap.isOpened():
        raise SystemExit(
            f"[GEF AI] {camera_device} ochilmadi. v4l2-ctl --list-devices bilan HiCamera qurilmasini tekshiring."
        )

    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    cap.set(cv2.CAP_PROP_FPS, 30)

    try:
        ok, first_frame = cap.read()
        if not ok:
            raise SystemExit("[GEF AI] Kameradan kadr olinmadi.")
        polygon_points = select_roi(cv2, first_frame, roi_path)
        polygon = np.asarray(polygon_points, dtype=np.int32)
        cv2.namedWindow("GEF AI - Railway Queue", cv2.WINDOW_NORMAL)

        next_analysis = 0.0
        latest_count = 0
        latest_status = "waiting"
        latest_sent = "hali yuborilmadi"
        latest_boxes = []
        print("[GEF AI] Ishga tushdi. Har 20 sekundda hisob va JSON yuboriladi. Q - chiqish.")

        while True:
            ok, frame = cap.read()
            if not ok:
                print("[GEF AI] Kamera kadri olinmadi; qayta urinilmoqda.")
                time.sleep(0.5)
                continue

            now = time.monotonic()
            if now >= next_analysis:
                try:
                    result = model.predict(
                        source=frame,
                        conf=confidence,
                        iou=0.50,
                        imgsz=640,
                        device="cpu",
                        verbose=False,
                    )[0]

                    detections = []
                    if result.boxes is not None:
                        for box in result.boxes:
                            class_id = int(box.cls[0].item())
                            if class_id not in selected_ids:
                                continue
                            x1, y1, x2, y2 = [int(v) for v in box.xyxy[0].tolist()]
                            center = ((x1 + x2) // 2, (y1 + y2) // 2)
                            inside = cv2.pointPolygonTest(polygon, center, False) >= 0
                            if inside:
                                detections.append((x1, y1, x2, y2, float(box.conf[0].item())))

                    latest_count = len(detections)
                    latest_boxes = detections
                    captured_at = datetime.now().astimezone().isoformat(timespec="seconds")
                    payload = {
                        "station_id": station_id,
                        "camera_id": camera_id,
                        "category": category,
                        "cars": latest_count,
                        "captured_at": captured_at,
                    }

                    try:
                        response = post_count(api_url, api_key, payload)
                        latest_status = str(response.get("status", "sent"))
                        latest_sent = datetime.now().strftime("%H:%M:%S")
                        print(
                            f"[GEF AI] {latest_count} ta | {latest_status} | "
                            f"server: {response.get('ok', False)}"
                        )
                    except Exception as exc:
                        latest_status = "send error"
                        print(f"[GEF AI] JSON yuborilmadi: {exc}", file=sys.stderr)

                    next_analysis = now + interval
                except Exception as exc:
                    print(f"[GEF AI] Tahlil xatosi: {exc}", file=sys.stderr)
                    latest_status = "inference error"
                    next_analysis = now + interval

            drawn = frame.copy()
            overlay = drawn.copy()
            cv2.fillPoly(overlay, [polygon], (0, 220, 255))
            cv2.addWeighted(overlay, 0.10, drawn, 0.90, 0, drawn)
            cv2.polylines(drawn, [polygon], True, (0, 220, 255), 2)
            for x1, y1, x2, y2, score in latest_boxes:
                cv2.rectangle(drawn, (x1, y1), (x2, y2), (0, 220, 0), 2)
                cv2.putText(drawn, f"toy_car {score:.2f}", (x1, max(18, y1 - 6)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 220, 0), 2)

            cv2.rectangle(drawn, (8, 8), (520, 78), (20, 24, 20), -1)
            cv2.putText(drawn, f"GEF AI | Cars in ROI: {latest_count}", (22, 38),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
            cv2.putText(drawn, f"API: {latest_status} | Last send: {latest_sent}", (22, 64),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (230, 230, 230), 1)
            cv2.imshow("GEF AI - Railway Queue", drawn)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), ord("Q"), 27):
                break

        return 0
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n[GEF AI] To‘xtatildi.")
        raise SystemExit(130)
