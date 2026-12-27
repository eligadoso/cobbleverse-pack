"""Panel web del server COBBLEVERSE: jugadores conectados + hard reset."""
import asyncio, hashlib, hmac, json, os, socket, struct, subprocess, time
from aiohttp import web

HOST, PORT = "127.0.0.1", 25565
CLAVE_FILE = "/etc/mcpanel.clave"   # "sal:sha256" (lo crea el dueño)
LOG = "/var/log/mc-sync.log"
intentos = {}

def _varint(n):
    out = b""
    while True:
        b = n & 0x7F; n >>= 7
        out += bytes([b | (0x80 if n else 0)])
        if not n: return out

def _leer_varint(s):
    n = shift = 0
    while True:
        b = s.recv(1)
        if not b: raise ConnectionError
        n |= (b[0] & 0x7F) << shift; shift += 7
        if not b[0] & 0x80: return n

def ping():
    t0 = time.time()
    with socket.create_connection((HOST, PORT), timeout=4) as s:
        h = _varint(0) + _varint(767) + _varint(len(HOST)) + HOST.encode() + struct.pack(">H", PORT) + _varint(1)
        s.sendall(_varint(len(h)) + h + b"\x01\x00")
        _leer_varint(s); _leer_varint(s); n = _leer_varint(s)
        data = b""
        while len(data) < n:
            c = s.recv(n - len(data))
            if not c: break
            data += c
    d = json.loads(data)
    p = d.get("players", {})
    return {"online": True, "conectados": p.get("online", 0), "max": p.get("max", 0),
            "jugadores": sorted(x["name"] for x in p.get("sample", []) or []),
            "version": d.get("version", {}).get("name", ""), "ms": int((time.time() - t0) * 1000)}

async def api_estado(_):
    try:
        r = await asyncio.to_thread(ping)
    except Exception:
        r = {"online": False, "conectados": 0, "max": 0, "jugadores": []}
    r["actualizando"] = os.path.exists("/run/mc-sync.lock")
    return web.json_response(r)

def clave_ok(c):
    try:
        sal, h = open(CLAVE_FILE).read().strip().split(":")
    except Exception:
        return False
    return hmac.compare_digest(hashlib.sha256((sal + c).encode()).hexdigest(), h)

async def api_reset(req):
    ip = req.headers.get("X-Real-IP", req.remote)
    ahora = time.time()
    lista = [t for t in intentos.get(ip, []) if ahora - t < 600]
    if len(lista) >= 5:
        return web.json_response({"ok": False, "error": "Demasiados intentos, espera 10 minutos."}, status=429)
    body = await req.json()
    if not clave_ok(str(body.get("clave", ""))):
        lista.append(ahora); intentos[ip] = lista
        return web.json_response({"ok": False, "error": "Clave incorrecta."}, status=403)
    if os.path.exists("/run/mc-sync.lock"):
        return web.json_response({"ok": False, "error": "Ya hay una actualización en curso."}, status=409)
    subprocess.Popen(["sudo", "-n", "/usr/local/sbin/mc-hardreset"], start_new_session=True)
    return web.json_response({"ok": True})

async def api_log(_):
    try:
        lineas = open(LOG, encoding="utf-8", errors="replace").read().splitlines()[-15:]
    except Exception:
        lineas = []
    return web.json_response({"log": [l for l in lineas if l.startswith("===") or "reinici" in l or "rror" in l]})

async def index(_):
    return web.FileResponse(os.path.join(os.path.dirname(__file__), "index.html"))

app = web.Application()
app.add_routes([web.get("/", index), web.get("/api/estado", api_estado),
                web.post("/api/hardreset", api_reset), web.get("/api/log", api_log)])
web.run_app(app, host="127.0.0.1", port=8090)
