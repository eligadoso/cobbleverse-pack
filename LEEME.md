# COBBLEVERSE Tilin: modpack con actualización automática

Server: `srv2310895.hstgr.cloud`

## Para jugar (Prism Launcher o Modrinth App)
1. En Prism: *Agregar instancia → Importar* y pega este enlace:
   `https://github.com/eligadoso/cobbleverse-pack/raw/main/instalar/COBBLEVERSE-Tilin-Prism.zip`
2. Ábrela. Antes de que arranque el juego, se bajan o actualizan los mods solos.
3. Listo. Cada vez que se agregue un mod, se instala la próxima vez que abras el juego.

## Si usas el launcher de CurseForge
CurseForge no puede actualizarse solo. Entra al canal `#mods` de Discord:
cada mod nuevo aparece ahí con un botón **Descargar**. Ponlo en tu carpeta `mods`.
Usa `/mods-pendientes` para ver lo que te falta.

## Estructura del repositorio
- `pack.toml`, `index.toml`: el índice del pack (packwiz).
- `mods/`, `resourcepacks/`, `shaderpacks/`: un `.pw.toml` por archivo con su enlace de descarga.
- `config/`, `datapacks/`, `options.txt`, `servers.dat`: archivos que se copian tal cual.
  `options.txt` y `servers.dat` solo se crean la primera vez (no pisan los tuyos).
- `bot/`: el bot de Discord del canal de mods (no forma parte del pack).
