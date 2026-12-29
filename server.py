#!/usr/bin/env python3
"""
Servidor relay opcional (cero dependencias) para ¡Aquí Estoy!
Permite enviar alertas y respuestas familiares por Internet / datos móviles
cuando los teléfonos no están en el mismo Wi-Fi de casa.

Creador de ¡Aquí Estoy!: Luis Angel Reyes Sanchez

Uso:
    python3 server.py --port 8080
"""

from __future__ import annotations

import argparse
import json
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()
# family_code -> { device_id -> member_dict }
FAMILIES: dict[str, dict[str, dict]] = {}
# (family_code, target_id) -> list[event_dict]
QUEUES: dict[tuple[str, str], list[dict]] = {}


def prune_stale() -> None:
    cutoff = time.time() - 600  # 10 minutos sin señal
    for code in list(FAMILIES.keys()):
        for did in list(FAMILIES[code].keys()):
            if FAMILIES[code][did].get("_ts", 0) < cutoff:
                FAMILIES[code].pop(did, None)
        if not FAMILIES[code]:
            FAMILIES.pop(code, None)


class RelayHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def _send_json(self, obj: dict, status: int = 200) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict:
        ln = int(self.headers.get("Content-Length", "0") or 0)
        if ln <= 0 or ln > 32768:
            return {}
        try:
            return json.loads(self.rfile.read(ln).decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self) -> None:  # noqa: N802
        p = urllib.parse.urlparse(self.path)
        if p.path == "/health":
            self._send_json({"ok": True, "service": "aqui-estoy-relay"})
            return
        if p.path == "/poll":
            qs = urllib.parse.parse_qs(p.query)
            code = (qs.get("family_code", [""])[0]).strip().upper()
            did = (qs.get("device_id", [""])[0]).strip()
            if not code or not did:
                self._send_json({"error": "family_code y device_id requeridos"}, 400)
                return
            with LOCK:
                prune_stale()
                members = [
                    {k: v for k, v in m.items() if not k.startswith("_")}
                    for m in FAMILIES.get(code, {}).values()
                ]
                events = QUEUES.pop((code, did), [])
            self._send_json({"members": members, "events": events})
            return
        self._send_json({"error": "Not found"}, 404)

    def do_POST(self) -> None:  # noqa: N802
        p = urllib.parse.urlparse(self.path)
        body = self._read_json()
        code = str(body.get("family_code", "")).strip().upper()
        if not code:
            self._send_json({"error": "family_code requerido"}, 400)
            return

        if p.path == "/heartbeat":
            did = str(body.get("device_id", "")).strip()
            if not did:
                self._send_json({"error": "device_id requerido"}, 400)
                return
            entry = {
                "device_id": did,
                "family_code": code,
                "nickname": str(body.get("nickname", "Familiar"))[:24],
                "name": str(body.get("name", ""))[:32],
                "emoji": str(body.get("emoji", "👤"))[:6],
                "color": str(body.get("color", "#2979FF"))[:12],
                "battery": int(body.get("battery", -1)),
                "status": "pausa" if body.get("status") == "pausa" else "disponible",
                "_ts": time.time(),
            }
            with LOCK:
                FAMILIES.setdefault(code, {})[did] = entry
            self._send_json({"ok": True})
            return

        if p.path == "/send":
            target_id = str(body.get("target_id", "")).strip()
            if not target_id:
                self._send_json({"error": "target_id requerido"}, 400)
                return
            with LOCK:
                q = QUEUES.setdefault((code, target_id), [])
                if len(q) < 20:
                    q.append(body)
            self._send_json({"ok": True})
            return

        self._send_json({"error": "Not found"}, 404)


def main() -> None:
    ap = argparse.ArgumentParser(description="Servidor relay ¡Aquí Estoy!")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), RelayHandler)
    print(f"Relay ¡Aquí Estoy! escuchando en http://{args.host}:{args.port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
