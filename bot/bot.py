"""Bot de mods de COBBLEVERSE.

- Revisa el pack packwiz publicado (pack.toml / index.toml) cada pocos minutos.
- Cuando aparece un mod nuevo o una versión nueva, lo publica en el canal de mods
  con un botón "Descargar".
- Al apretar el botón, el bot le da el archivo (o el enlace) a esa persona y la
  marca como descargada.
- /mods-pendientes: muestra lo que te falta.  /estado: (admins) quién está al día.

Variables de entorno (archivo .env al lado):
  DISCORD_TOKEN, CANAL_MODS_ID, PACK_URL (url de pack.toml)
"""
import asyncio, io, os, sqlite3, tomllib, urllib.parse
import aiohttp, discord
from discord import app_commands
from discord.ext import tasks

def _env():
    p = os.path.join(os.path.dirname(__file__), ".env")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8"):
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.strip().split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())
_env()
TOKEN = os.environ["DISCORD_TOKEN"]
CANAL = int(os.environ["CANAL_MODS_ID"])
PACK_URL = os.environ["PACK_URL"]
INTERVALO_MIN = int(os.environ.get("INTERVALO_MIN", "5"))
PUBLICAR_AL_INICIO = [x.strip() for x in os.environ.get("PUBLICAR_AL_INICIO", "").split(",")]
LIMITE_ADJUNTO = 9 * 1024 * 1024  # Discord sin boost: 10 MB

db = sqlite3.connect(os.path.join(os.path.dirname(__file__), "mods.db"))
db.executescript("""
CREATE TABLE IF NOT EXISTS mods(slug TEXT PRIMARY KEY, nombre TEXT, archivo TEXT, url TEXT,
  hash TEXT, carpeta TEXT, mensaje INTEGER, activo INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS descargas(usuario INTEGER, slug TEXT, hash TEXT,
  PRIMARY KEY(usuario, slug));
""")

def base_url():
    return PACK_URL.rsplit("/", 1)[0] + "/"

async def leer_pack(s: aiohttp.ClientSession):
    """Devuelve {slug: {...}} de los mods del pack (solo carpeta mods/)."""
    async with s.get(PACK_URL) as r:
        pack = tomllib.loads(await r.text())
    async with s.get(base_url() + pack["index"]["file"]) as r:
        index = tomllib.loads(await r.text())
    mods = {}
    for f in index.get("files", []):
        ruta = f["file"]
        if not ruta.startswith("mods/"):
            continue
        slug = ruta.split("/", 1)[1]
        if f.get("metafile"):
            async with s.get(base_url() + urllib.parse.quote(ruta)) as r:
                m = tomllib.loads(await r.text())
            if m.get("side") == "server":
                continue
            mods[slug] = dict(nombre=m.get("name", slug), archivo=m["filename"],
                              url=m["download"]["url"], hash=f["hash"], carpeta="mods")
        else:  # jar subido tal cual al repo
            mods[slug] = dict(nombre=slug, archivo=slug, url=base_url() + urllib.parse.quote(ruta),
                              hash=f["hash"], carpeta="mods")
    return mods

class Vista(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Descargar", style=discord.ButtonStyle.green, emoji="⬇️",
                       custom_id="mod:descargar")
    async def descargar(self, it: discord.Interaction, _):
        fila = db.execute("SELECT slug,nombre,archivo,url,hash FROM mods WHERE mensaje=?",
                          (it.message.id,)).fetchone()
        if not fila:
            return await it.response.send_message("Este mod ya no está en el pack.", ephemeral=True)
        slug, nombre, archivo, url, h = fila
        await it.response.defer(ephemeral=True, thinking=True)
        db.execute("INSERT OR REPLACE INTO descargas VALUES(?,?,?)", (it.user.id, slug, h)); db.commit()
        archivo_dc = None
        try:
            async with aiohttp.ClientSession() as s, s.get(url) as r:
                if r.status == 200 and (r.content_length or 0) <= LIMITE_ADJUNTO:
                    datos = await r.read()
                    if len(datos) <= LIMITE_ADJUNTO:
                        archivo_dc = discord.File(io.BytesIO(datos), filename=archivo)
        except Exception:
            pass
        txt = f"✅ Marcado como descargado: **{nombre}**\nPonlo en tu carpeta `mods`."
        if archivo_dc:
            await it.followup.send(txt, file=archivo_dc, ephemeral=True)
        else:
            await it.followup.send(txt + f"\nEs pesado para Discord, bájalo aquí: {url}", ephemeral=True)

class Bot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        self.add_view(Vista())
        await self.tree.sync()
        self.revisar.start()

    @tasks.loop(minutes=INTERVALO_MIN)
    async def revisar(self):
        canal = self.get_channel(CANAL) or await self.fetch_channel(CANAL)
        try:
            async with aiohttp.ClientSession() as s:
                mods = await leer_pack(s)
        except Exception as e:
            print("No pude leer el pack:", e); return
        conocidos = {r[0]: r for r in db.execute("SELECT slug,hash,mensaje,activo FROM mods")}
        primera_vez = not conocidos
        if primera_vez:  # los de CurseForge ya tienen el modpack base: se registra sin publicar
            for slug, m in mods.items():
                if any(x and x in slug for x in PUBLICAR_AL_INICIO):
                    continue
                db.execute("INSERT OR REPLACE INTO mods VALUES(?,?,?,?,?,?,NULL,2)",
                           (slug, m["nombre"], m["archivo"], m["url"], m["hash"], m["carpeta"]))
            db.commit()
            conocidos = {r[0]: r for r in db.execute("SELECT slug,hash,mensaje,activo FROM mods")}
        for slug, m in sorted(mods.items()):
            viejo = conocidos.get(slug)
            if viejo and viejo[1] == m["hash"] and viejo[3]:
                continue
            nuevo = viejo is None
            emb = discord.Embed(
                title=("🆕 Mod nuevo: " if nuevo else "🔄 Mod actualizado: ") + m["nombre"],
                description=f"Archivo: `{m['archivo']}`\nVa en la carpeta `mods`.",
                color=0x2ecc71 if nuevo else 0x3498db)
            msg = await canal.send(embed=emb, view=Vista())
            db.execute("INSERT OR REPLACE INTO mods VALUES(?,?,?,?,?,?,?,1)",
                       (slug, m["nombre"], m["archivo"], m["url"], m["hash"], m["carpeta"], msg.id))
            db.commit()
            await asyncio.sleep(1.2)
        for slug, r in conocidos.items():  # mods quitados del pack
            if slug not in mods and r[3]:
                db.execute("UPDATE mods SET activo=0 WHERE slug=?", (slug,)); db.commit()
                await canal.send(f"🗑️ Se quitó del pack: **{slug}**. Bórralo de tu carpeta `mods`.")

    @revisar.before_loop
    async def antes(self):
        await self.wait_until_ready()

bot = Bot()

def pendientes(uid):
    return db.execute("""SELECT m.nombre, m.mensaje FROM mods m LEFT JOIN descargas d
        ON d.slug=m.slug AND d.usuario=? AND d.hash=m.hash
        WHERE m.activo=1 AND d.usuario IS NULL ORDER BY m.nombre""", (uid,)).fetchall()

@bot.tree.command(name="mods-pendientes", description="Mods que te faltan descargar")
async def mods_pendientes(it: discord.Interaction):
    p = pendientes(it.user.id)
    if not p:
        return await it.response.send_message("🎉 Tienes todo al día.", ephemeral=True)
    lineas = [f"• [{n}](https://discord.com/channels/{it.guild_id}/{CANAL}/{mid})" for n, mid in p]
    txt = f"Te faltan **{len(p)}** mods:\n" + "\n".join(lineas)
    await it.response.send_message(txt[:1990], ephemeral=True)

@bot.tree.command(name="estado", description="(Admins) Quién tiene los mods al día")
@app_commands.default_permissions(manage_guild=True)
async def estado(it: discord.Interaction):
    total = db.execute("SELECT COUNT(*) FROM mods WHERE activo=1").fetchone()[0]
    filas = db.execute("""SELECT d.usuario, COUNT(*) FROM descargas d JOIN mods m
        ON m.slug=d.slug AND m.hash=d.hash AND m.activo=1 GROUP BY d.usuario""").fetchall()
    if not filas:
        return await it.response.send_message("Nadie ha descargado nada todavía.", ephemeral=True)
    lineas = [f"<@{u}>: {n}/{total}" + (" ✅" if n >= total else "") for u, n in filas]
    await it.response.send_message("\n".join(lineas)[:1990], ephemeral=True,
                                   allowed_mentions=discord.AllowedMentions.none())

bot.run(TOKEN)
