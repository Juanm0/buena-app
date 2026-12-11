#!/usr/bin/env python3
"""Editor local de Xuper TV (sin PHP).

Servidor solo para esta PC (127.0.0.1): edita argentina.txt y catalogo.json
(el 4K vive adentro de catalogo.json, seccion "4k"), y trae el catalogo de
Magis (captura guardada o en vivo via Node).
Al iniciar revisa el repo del creador y actualiza solo el cliente Magis
(magis-lib/) si hay version nueva. No sale nada a internet salvo esas
descargas y la consulta en vivo a Magis cuando se pide.
"""
import json
import os
import shutil
import subprocess
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE = Path(__file__).resolve().parent
EDITABLE = {"argentina.txt", "catalogo.txt"}
STATIC = {"index.html", "portal-magis.json", "LEEME-catalogo.txt"}
HOST = "127.0.0.1"
PORTS = [8765, 8766, 8767, 8768]
MAX_BYTES = 4 * 1024 * 1024

CREATOR_RAW = "https://raw.githubusercontent.com/cristianco7/XUPER-HYDRA-PORT-WEBOS/master"
MAGIS_SERVICE_PATH = "webos/services/com.webosflux.xuptertv.fidelity.service"
MAGIS_FILES = ["magis.js", "dnsx.js", "upstream.js"]
MAGIS_LIB = BASE / "magis-lib"
MAGIS_HOME_JS = BASE / "magis-home.js"


def magis_version_file() -> Path:
    return MAGIS_LIB / "version.txt"


def current_magis_version() -> str:
    try:
        return magis_version_file().read_text(encoding="utf-8").strip()
    except Exception:
        return ""


def fetch_text(url: str, timeout: float = 20.0) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (XuperTV-Editor)", "Cache-Control": "no-cache"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def tmdb_api_key() -> str:
    env_key = os.environ.get("TMDB_API_KEY", "").strip()
    if env_key:
        return env_key
    candidates = [
        BASE / "local.properties",
        Path(r"C:\Users\Juan_\Desktop\quilmestv\proj\local.properties"),
    ]
    for candidate in candidates:
        try:
            for line in candidate.read_text(encoding="utf-8", errors="replace").splitlines():
                if "=" in line and line.split("=", 1)[0].strip() == "TMDB_API_KEY":
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
        except Exception:
            continue
    return ""


def creator_version() -> str:
    data = json.loads(fetch_text(f"{CREATOR_RAW}/version.json"))
    return str(data.get("version", "")).strip()


def update_magis_lib(force: bool = False) -> dict:
    """Baja el cliente Magis del creador si hay version nueva (automatico al iniciar)."""
    latest = creator_version()
    current = current_magis_version()
    if not latest:
        return {"updated": False, "reason": "sin-version-remota", "current": current}
    if latest == current and not force and all((MAGIS_LIB / f).is_file() for f in MAGIS_FILES):
        return {"updated": False, "reason": "ya-actualizado", "current": current, "latest": latest}
    MAGIS_LIB.mkdir(parents=True, exist_ok=True)
    for name in MAGIS_FILES:
        text = fetch_text(f"{CREATOR_RAW}/{MAGIS_SERVICE_PATH}/{name}", timeout=40)
        if name == "magis.js":
            # Igual que la app: mas rescates de semillas ante bloqueo regional.
            text = text.replace("SEED_RESCUE_ROUNDS = 3", "SEED_RESCUE_ROUNDS = 12", 1)
        tmp = MAGIS_LIB / (name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(MAGIS_LIB / name)
    magis_version_file().write_text(latest + "\n", encoding="utf-8")
    return {"updated": True, "from": current, "to": latest}


def git_push_changes() -> dict:
    """Commit+push de catalogo.txt y argentina.txt de esta carpeta a GitHub."""

    def run(*args: str, timeout: float = 240.0):
        return subprocess.run(
            ["git", "-C", str(BASE), *args],
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    run("add", "catalogo.txt", "argentina.txt")
    staged = run("diff", "--cached", "--quiet")
    if staged.returncode == 0:
        return {"pushed": False, "reason": "sin-cambios"}
    commit = run("commit", "-m", "catalogo/argentina: actualizacion desde el editor local")
    if commit.returncode != 0:
        raise RuntimeError((commit.stderr or commit.stdout).strip()[-300:])
    push = run("push", "origin", "master")
    if push.returncode != 0:
        raise RuntimeError((push.stderr or push.stdout).strip()[-300:])
    rev = run("rev-parse", "--short", "HEAD")
    return {"pushed": True, "commit": rev.stdout.strip()}


def auto_update_in_background() -> None:
    try:
        result = update_magis_lib()
        if result.get("updated"):
            print(f"[magis] actualizado automaticamente: {result.get('from')} -> {result.get('to')}", flush=True)
    except Exception as error:  # sin internet no pasa nada: se usa la copia actual
        print(f"[magis] no se pudo revisar la version nueva: {error}", flush=True)


def validate(name: str, content: str) -> str | None:
    if len(content.encode("utf-8")) > MAX_BYTES:
        return "El archivo es demasiado grande."
    if name.endswith(".json"):
        try:
            json.loads(content)
        except Exception as error:
            return f"JSON invalido: {error}"
    if name == "argentina.txt":
        if not content.lstrip("\ufeff").startswith("#EXTM3U"):
            return "La lista debe empezar con #EXTM3U."
        if "#EXTINF:" not in content:
            return "La lista no contiene canales #EXTINF."
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "XuperEditor/1.0"

    def log_message(self, fmt, *args):  # log corto por consola
        print(f"{self.command} {self.path}", flush=True)

    def _send(self, code: int, body: bytes, content_type: str = "application/json; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _file_query(self) -> str:
        query = parse_qs(urlparse(self.path).query)
        return (query.get("file") or [""])[0]

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path in ("/", "/index.html"):
            data = (BASE / "index.html").read_bytes()
            return self._send(200, data, "text/html; charset=utf-8")
        if path == "/api/read":
            name = self._file_query()
            if name not in EDITABLE:
                return self._json(400, {"error": "Archivo no permitido."})
            target = BASE / name
            if not target.is_file():
                return self._json(404, {"error": f"No existe {name}."})
            return self._json(200, {"name": name, "content": target.read_text(encoding="utf-8")})
        if path == "/api/magis-version":
            try:
                latest = creator_version()
            except Exception as error:
                return self._json(200, {"current": current_magis_version(), "latest": "", "error": str(error)})
            return self._json(200, {"current": current_magis_version(), "latest": latest})
        if path == "/api/magis-home":
            return self._magis_home(parsed)
        if path == "/api/magis-search":
            return self._magis_search(parsed)
        if path == "/api/tmdb-search":
            return self._tmdb_search(parsed)
        if path.startswith("/api/"):
            return self._json(404, {"error": "Ruta desconocida."})
        static_name = path.lstrip("/")
        if static_name in STATIC:
            target = BASE / static_name
            if not target.is_file():
                return self._json(404, {"error": "No existe."})
            ctype = "application/json; charset=utf-8" if static_name.endswith(".json") else "text/html; charset=utf-8"
            return self._send(200, target.read_bytes(), ctype)
        return self._json(404, {"error": "No encontrado."})

    def _run_magis_node(self, args: list) -> dict:
        if not MAGIS_HOME_JS.is_file():
            return {"ok": False, "error": "Falta magis-home.js."}
        node = shutil.which("node")
        if not node:
            return {"ok": False, "error": "No se encontro Node.js en esta PC."}
        try:
            proc = subprocess.run(
                [node, str(MAGIS_HOME_JS)] + args,
                cwd=str(BASE),
                capture_output=True,
                text=True,
                timeout=240,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "Magis tardo demasiado en responder (semillas ocupadas). Reintenta en unos minutos."}
        lines = [line for line in proc.stdout.splitlines() if line.strip().startswith("{")]
        for line in reversed(lines):
            try:
                return json.loads(line)
            except Exception:
                continue
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
        return {"ok": False, "error": "Magis no respondio desde esta red.", "detail": " | ".join(tail)}

    def _magis_home(self, parsed) -> None:
        query = parse_qs(parsed.query)
        root = (query.get("root") or ["movies"])[0]
        page = (query.get("page") or ["1"])[0]
        if root not in {"movies", "series", "featured", "kids", "anime", "free"}:
            return self._json(400, {"ok": False, "error": "Raiz invalida."})
        return self._json(200, self._run_magis_node([root, page]))

    def _magis_search(self, parsed) -> None:
        query = parse_qs(parsed.query)
        term = (query.get("q") or [""])[0].strip()
        page = (query.get("page") or ["1"])[0]
        if not term:
            return self._json(400, {"ok": False, "error": "Escribi un titulo para buscar."})
        return self._json(200, self._run_magis_node(["search", term, page]))

    def _tmdb_search(self, parsed) -> None:
        query = parse_qs(parsed.query)
        term = (query.get("q") or [""])[0].strip()
        page = (query.get("page") or ["1"])[0]
        if not term:
            return self._json(400, {"ok": False, "error": "Escribi un titulo para buscar."})
        api_key = tmdb_api_key()
        if not api_key:
            return self._json(200, {"ok": False, "error": "Sin clave de TMDB configurada en esta PC."})
        from urllib.parse import quote

        url = (
            "https://api.themoviedb.org/3/search/multi?api_key=" + api_key
            + "&query=" + quote(term) + "&page=" + page + "&language=es-ES&include_adult=false"
        )
        try:
            data = json.loads(fetch_text(url, timeout=30))
        except Exception as error:
            return self._json(200, {"ok": False, "error": f"TMDB no respondio: {error}"})
        items = []
        for result in data.get("results") or []:
            media = result.get("media_type")
            if media not in ("movie", "tv"):
                continue
            date = result.get("release_date") or result.get("first_air_date") or ""
            poster = result.get("poster_path") or ""
            backdrop = result.get("backdrop_path") or ""
            items.append({
                "id": "",
                "magis": "",
                "titulo": result.get("title") or result.get("name") or "",
                "tipo": "serie" if media == "tv" else "pelicula",
                "anio": date[:4] if len(date) >= 4 else "",
                "sinopsis": result.get("overview") or "",
                "poster": ("https://image.tmdb.org/t/p/w500" + poster) if poster else "",
                "fondo": ("https://image.tmdb.org/t/p/w1280" + backdrop) if backdrop else (("https://image.tmdb.org/t/p/w500" + poster) if poster else ""),
                "generos": [],
                "director": "",
                "actores": "",
                "puntuacion": str(result.get("vote_average") or ""),
                "duracion": "",
                "fila": "TMDB",
                "raiz": "tmdb",
            })
        return self._json(200, {"ok": True, "root": "tmdb", "page": 1, "items": items})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b""
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            return self._json(400, {"error": "Solicitud invalida."})
        if parsed.path == "/api/save":
            name = self._file_query()
            if name not in EDITABLE:
                return self._json(400, {"error": "Archivo no permitido."})
            content = body.get("content")
            if not isinstance(content, str):
                return self._json(400, {"error": "Falta el contenido."})
            problem = validate(name, content)
            if problem:
                return self._json(422, {"error": problem})
            if not content.endswith("\n"):
                content += "\n"
            target = BASE / name
            tmp = BASE / (name + ".tmp")
            tmp.write_text(content, encoding="utf-8")
            tmp.replace(target)
            return self._json(200, {"ok": True, "name": name, "bytes": len(content.encode("utf-8"))})
        if parsed.path == "/api/git-push":
            try:
                result = git_push_changes()
            except Exception as error:
                return self._json(200, {"ok": False, "error": str(error)})
            return self._json(200, {"ok": True, **result})
        if parsed.path == "/api/magis-update":
            try:
                result = update_magis_lib(force=bool(body.get("force")))
            except Exception as error:
                return self._json(200, {"ok": False, "error": str(error)})
            return self._json(200, {"ok": True, **result})
        return self._json(404, {"error": "Ruta desconocida."})


def main() -> None:
    threading.Thread(target=auto_update_in_background, daemon=True).start()
    server = None
    last_error: Exception | None = None
    for port in PORTS:
        try:
            server = ThreadingHTTPServer((HOST, port), Handler)
            break
        except OSError as error:
            last_error = error
    if server is None:
        raise SystemExit(f"No se pudo abrir ningun puerto libre ({PORTS}): {last_error}")
    url = f"http://{HOST}:{server.server_address[1]}/"
    print(f"Editor de Xuper TV en {url}  (Ctrl+C para cerrar)", flush=True)

    def open_browser() -> None:
        try:
            import webbrowser

            webbrowser.open(url)
        except Exception:
            pass

    threading.Timer(0.8, open_browser).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEditor cerrado.", flush=True)


if __name__ == "__main__":
    main()
