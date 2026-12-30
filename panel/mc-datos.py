"""Lee datos de jugadores del mundo (solo lectura) y los imprime como JSON.
Lo ejecuta root vía sudo desde el panel: medallas (logros cobbleverse:trainer/*),
tiempo de juego, última conexión y equipo actual de cada jugador."""
import gzip, json, os, sys
import nbtlib

D = "/home/amp/.ampdata/instances/COBBLEVERSE01/Minecraft"
W = os.path.join(D, "world")

def nombres():
    out = {}
    try:
        for u in json.load(open(os.path.join(D, "usercache.json"))):
            out[u["uuid"]] = u["name"]
    except Exception:
        pass
    return out

def equipo(uuid):
    p = os.path.join(W, "pokemon", "playerpartystore", uuid[:2], uuid + ".dat")
    try:
        n = nbtlib.load(p)
    except Exception:
        return []
    res = []
    for i in range(6):
        s = n.get(f"Slot{i}")
        if not s or "Species" not in s:
            continue
        nick = ""
        try:
            nk = s.get("Nickname")
            if nk:
                nick = json.loads(str(nk)).get("text", "") if str(nk).startswith("{") else str(nk)
        except Exception:
            nick = ""
        res.append({"especie": str(s["Species"]).split(":")[-1], "nivel": int(s.get("Level", 0)),
                    "shiny": bool(int(s.get("Shiny", 0))), "forma": str(s.get("FormId", "normal")),
                    "apodo": nick})
    return res

def main():
    nom = nombres()
    jugadores = []
    adv_dir = os.path.join(W, "advancements")
    for f in sorted(os.listdir(adv_dir)) if os.path.isdir(adv_dir) else []:
        if not f.endswith(".json"):
            continue
        uuid = f[:-5]
        try:
            adv = json.load(open(os.path.join(adv_dir, f)))
        except Exception:
            continue
        medallas = {}
        for k, v in adv.items():
            if k.startswith("cobbleverse:trainer/") and isinstance(v, dict) and v.get("done"):
                fechas = list((v.get("criteria") or {}).values())
                medallas["/".join(k.split("/")[-2:])] = min(fechas) if fechas else None
        juego = 0
        try:
            st = json.load(open(os.path.join(W, "stats", f)))
            juego = int(st.get("stats", {}).get("minecraft:custom", {}).get("minecraft:play_time", 0)) // 20 // 60
        except Exception:
            pass
        pd = os.path.join(W, "playerdata", uuid + ".dat")
        ultima = int(os.path.getmtime(pd)) if os.path.exists(pd) else None
        jugadores.append({"uuid": uuid, "nombre": nom.get(uuid, uuid[:8]), "medallas": medallas,
                          "minutos": juego, "ultima": ultima, "equipo": equipo(uuid)})
    json.dump({"jugadores": jugadores}, sys.stdout)

main()
