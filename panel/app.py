"""Panel web del server COBBLEVERSE: jugadores conectados + hard reset."""
import asyncio, hashlib, hmac, json, os, re, secrets, socket, struct, subprocess, time, tomllib, urllib.parse
import aiohttp
from aiohttp import web

HOST, PORT = "127.0.0.1", 25565
CLAVE_FILE = "/etc/mcpanel.clave"   # "sal:sha256" (lo crea el dueño)
LOG = "/var/log/mc-sync.log"
intentos = {}
sesiones = {}  # token -> vence
PACK_URL = "https://raw.githubusercontent.com/eligadoso/cobbleverse-pack/main/pack.toml"
_cache_pack = {"t": 0, "mods": {}}
CHAT_RE = re.compile(r"^\[(\d\d:\d\d:\d\d)\] \[Server thread/INFO\]: (?:\[Not Secure\] )?<([A-Za-z0-9_]{2,16})> (.*)$")

def ctl(*args):
    return subprocess.run(["sudo", "-n", "/usr/local/sbin/mc-ctl", *args], capture_output=True, text=True, timeout=30).stdout

def autorizado(req):
    t = req.headers.get("X-Token", "")
    v = sesiones.get(t)
    return bool(v and v > time.time())

def limitar(req):
    ip = req.headers.get("X-Real-IP", req.remote)
    ahora = time.time()
    lista = [t for t in intentos.get(ip, []) if ahora - t < 600]
    intentos[ip] = lista
    return ip, lista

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

def _no(): return web.json_response({"ok": False, "error": "Inicia sesión de nuevo."}, status=401)

async def api_login(req):
    ip, lista = limitar(req)
    if len(lista) >= 5:
        return web.json_response({"ok": False, "error": "Demasiados intentos, espera 10 minutos."}, status=429)
    body = await req.json()
    if not clave_ok(str(body.get("clave", ""))):
        lista.append(time.time())
        return web.json_response({"ok": False, "error": "Clave incorrecta."}, status=403)
    t = secrets.token_urlsafe(24); sesiones[t] = time.time() + 12 * 3600
    return web.json_response({"ok": True, "token": t})

async def api_accion(req):
    if not autorizado(req): return _no()
    a = req.match_info["accion"]
    if a not in ("start", "stop"): raise web.HTTPNotFound()
    await asyncio.to_thread(ctl, a)
    return web.json_response({"ok": True})

async def mods_pack():
    if time.time() - _cache_pack["t"] < 120: return _cache_pack["mods"]
    base = PACK_URL.rsplit("/", 1)[0] + "/"
    out = {}
    async with aiohttp.ClientSession() as s:
        async with s.get(PACK_URL) as r: pack = tomllib.loads(await r.text())
        async with s.get(base + pack["index"]["file"]) as r: idx = tomllib.loads(await r.text())
        async def uno(f):
            if f.get("metafile"):
                async with s.get(base + urllib.parse.quote(f["file"])) as r: m = tomllib.loads(await r.text())
                if m.get("side") != "client": out[m["filename"]] = m.get("name", m["filename"])
            else:
                n = f["file"].split("/", 1)[1]; out[n] = n
        await asyncio.gather(*(uno(f) for f in idx.get("files", []) if f["file"].startswith("mods/")))
    _cache_pack.update(t=time.time(), mods=out)
    return out

async def api_pendientes(_):
    try:
        pack = await mods_pack()
        instalados = set(l.strip() for l in (await asyncio.to_thread(ctl, "mods")).splitlines() if l.strip())
    except Exception as e:
        return web.json_response({"ok": False, "error": str(e)})
    if not instalados:
        return web.json_response({"ok": False, "error": "No pude leer los mods del server."})
    nuevos = sorted(n for n in pack if n not in instalados)
    quitar = sorted(n for n in instalados if n not in pack)
    return web.json_response({"ok": True, "nuevos": nuevos, "quitar": quitar})

async def api_chat(req):
    if not autorizado(req): return _no()
    txt = await asyncio.to_thread(ctl, "chat")
    msgs = []
    for l in txt.splitlines():
        m = CHAT_RE.match(l.strip())
        if m: msgs.append({"hora": m.group(1), "jugador": m.group(2), "texto": m.group(3)})
    return web.json_response({"ok": True, "mensajes": msgs[-150:]})

async def api_reset(req):
    if not autorizado(req): return _no()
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
                web.post("/api/hardreset", api_reset), web.get("/api/log", api_log),
                web.post("/api/login", api_login), web.post("/api/accion/{accion}", api_accion),
                web.get("/api/pendientes", api_pendientes), web.get("/api/chat", api_chat)])
web.run_app(app, host="127.0.0.1", port=8090)
