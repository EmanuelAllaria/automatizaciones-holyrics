import html
import logging
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from http.cookiejar import CookieJar
from pathlib import Path

from config import Config
from enlaces import Enlace, TipoEnlace
from nombres import limpiar_base
from tiempos import estimar_descarga, texto_duracion, texto_espera

log = logging.getLogger("holyrics")

SCOPES_DRIVE = ["https://www.googleapis.com/auth/drive.readonly"]
_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)
_MIME_CARPETA = "application/vnd.google-apps.folder"
_MIME_ATAJO = "application/vnd.google-apps.shortcut"
_MIME_NATIVO = "application/vnd.google-apps."
_ARCHIVO_PUBLICO = re.compile(
    r"https://drive\.google\.com/file/d/([a-zA-Z0-9_-]+)", re.IGNORECASE
)
_CARPETA_PUBLICA = re.compile(
    r"https://drive\.google\.com/drive/folders/([a-zA-Z0-9_-]+)", re.IGNORECASE
)
_CONFIRM = re.compile(r"confirm=([0-9A-Za-z_-]+)")
_UUID = re.compile(r'name="uuid"\s+value="([^"]+)"')
_NOMBRE_UTF = re.compile(r"filename\*\s*=\s*UTF-8''([^;]+)", re.IGNORECASE)
_NOMBRE = re.compile(r'filename\s*=\s*"([^"]+)"|filename\s*=\s*([^;]+)', re.IGNORECASE)


class ErrorDescarga(Exception):
    pass


@dataclass
class ResultadoDescarga:
    archivos: list[tuple[str, Path]] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)
    omitidos: list[str] = field(default_factory=list)


def login_drive(cfg: Config) -> Path:
    """Abre el navegador para autorizar Drive con la cuenta de multimedia y guarda token.json."""
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as e:
        raise ErrorDescarga("Faltan las librerías de Google. Corré instalar.bat.") from e

    if not cfg.drive_credentials.is_file():
        raise ErrorDescarga(
            f"No está {cfg.drive_credentials.name}. Bajá el cliente OAuth de escritorio "
            "desde Google Cloud y guardalo con ese nombre en la carpeta del programa."
        )
    flujo = InstalledAppFlow.from_client_secrets_file(str(cfg.drive_credentials), SCOPES_DRIVE)
    creds = flujo.run_local_server(port=0, prompt="consent")
    cfg.drive_token.write_text(creds.to_json(), encoding="utf-8")
    return cfg.drive_token


def bajar_enlace(enlace: Enlace, carpeta: Path, cfg: Config) -> ResultadoDescarga:
    carpeta.mkdir(parents=True, exist_ok=True)
    if enlace.tipo is TipoEnlace.YOUTUBE:
        return _bajar_youtube(enlace, carpeta, cfg)
    if enlace.tipo is TipoEnlace.DRIVE_ARCHIVO:
        return _bajar_drive_archivo(enlace.id, carpeta, cfg)
    if enlace.tipo is TipoEnlace.DRIVE_CARPETA:
        return _bajar_drive_carpeta(enlace.id, carpeta, cfg)
    return ResultadoDescarga(errores=[f"Link no reconocido: {enlace.url}"])


def _avisar_espera_youtube(yt_dlp, enlace: Enlace, opciones: dict) -> None:
    consulta = dict(opciones)
    consulta["skip_download"] = True
    try:
        with yt_dlp.YoutubeDL(consulta) as ydl:
            info = ydl.extract_info(enlace.url, download=False)
    except Exception:
        log.info("YouTube: no se pudo estimar el tiempo; la descarga puede tardar un rato")
        return
    if not info:
        return
    entradas = [e for e in (info.get("entries") or []) if e] if enlace.playlist else [info]
    duracion = sum(float(e.get("duration") or 0) for e in entradas)
    tamano = 0
    for entrada in entradas:
        tamano += int(entrada.get("filesize") or entrada.get("filesize_approx") or 0)
        for pedido in entrada.get("requested_formats") or []:
            tamano += int(pedido.get("filesize") or pedido.get("filesize_approx") or 0)
    espera = estimar_descarga(duracion or None, tamano or None)
    if enlace.playlist:
        log.info(
            "YouTube playlist: %d video(s), %s en total. La descarga puede tardar %s",
            len(entradas), texto_duracion(duracion), texto_espera(espera),
        )
    else:
        titulo = info.get("title") or enlace.id
        log.info(
            "YouTube '%s': dura %s. La descarga puede tardar %s",
            titulo, texto_duracion(duracion), texto_espera(espera),
        )


def _bajar_youtube(enlace: Enlace, carpeta: Path, cfg: Config) -> ResultadoDescarga:
    try:
        import yt_dlp
    except ImportError:
        return ResultadoDescarga(errores=["yt-dlp no está instalado; no se pueden bajar videos de YouTube"])

    resultado = ResultadoDescarga()
    destino = carpeta / f"yt-{enlace.id}"
    destino.mkdir(parents=True, exist_ok=True)
    opciones = _opciones_youtube(enlace, destino, cfg)
    _avisar_espera_youtube(yt_dlp, enlace, opciones)
    try:
        with yt_dlp.YoutubeDL(opciones) as ydl:
            info = ydl.extract_info(enlace.url, download=True)
    except Exception as e:
        if opciones.get("impersonate") is not None:
            log.info("YouTube falló con impersonate, se reintenta sin eso: %s", e)
            opciones.pop("impersonate", None)
            try:
                with yt_dlp.YoutubeDL(opciones) as ydl:
                    info = ydl.extract_info(enlace.url, download=True)
            except Exception as e2:
                resultado.errores.append(f"YouTube {enlace.url}: {e2}")
                return resultado
        else:
            resultado.errores.append(f"YouTube {enlace.url}: {e}")
            return resultado

    entradas = []
    if info is None:
        resultado.errores.append(f"YouTube {enlace.url}: no se pudo leer el video")
        return resultado
    if enlace.playlist:
        entradas = [e for e in (info.get("entries") or []) if e]
    else:
        entradas = [info]

    for entrada in entradas:
        video_id = entrada.get("id") or ""
        titulo = entrada.get("title") or video_id or "youtube"
        archivo = _archivo_youtube(destino, video_id)
        if archivo is None:
            resultado.errores.append(f"YouTube '{titulo}': no se encontró el archivo bajado")
            continue
        nombre = f"{titulo}{archivo.suffix.lower() or '.mp4'}"
        resultado.archivos.append((nombre, archivo))
    if not resultado.archivos and not resultado.errores:
        resultado.errores.append(f"YouTube {enlace.url}: no se bajó ningún video")
    return resultado


def _archivo_youtube(carpeta: Path, video_id: str) -> Path | None:
    if not video_id:
        return None
    candidatos = [
        p for p in carpeta.iterdir()
        if p.is_file() and p.stem == video_id and p.suffix.lower() not in {".part", ".ytdl", ".json"}
    ]
    if not candidatos:
        return None
    mp4 = next((p for p in candidatos if p.suffix.lower() == ".mp4"), None)
    return mp4 or candidatos[0]


def _opciones_youtube(enlace: Enlace, destino: Path, cfg: Config) -> dict:
    opciones = {
        "format": "bv*[vcodec^=avc1][height<=1080]+ba[ext=m4a]/bv*[vcodec^=avc1]+ba/b[vcodec^=avc1]/bv*+ba/b",
        "merge_output_format": "mp4",
        "outtmpl": str(destino / "%(id)s.%(ext)s"),
        "noplaylist": not enlace.playlist,
        "quiet": True,
        "noprogress": True,
        "ignoreerrors": enlace.playlist,
        "ffmpeg_location": _ubicacion_ffmpeg(cfg.ffmpeg),
    }
    runtimes = {}
    if shutil.which("deno"):
        runtimes["deno"] = {}
    if shutil.which("node"):
        runtimes["node"] = {}
    if runtimes:
        opciones["js_runtimes"] = runtimes
    try:
        from yt_dlp.networking.impersonate import ImpersonateTarget

        opciones["impersonate"] = ImpersonateTarget.from_str("chrome")
    except Exception:
        pass
    return opciones


def _ubicacion_ffmpeg(ffmpeg: str) -> str | None:
    ruta = Path(ffmpeg)
    if ruta.is_file():
        return str(ruta.parent)
    encontrado = shutil.which(ffmpeg)
    return str(Path(encontrado).parent) if encontrado else None


def _bajar_drive_archivo(archivo_id: str, carpeta: Path, cfg: Config) -> ResultadoDescarga:
    resultado = ResultadoDescarga()
    try:
        nombre, ruta, mime = _descargar_publico(archivo_id, carpeta)
        if _es_medio(nombre, mime):
            resultado.archivos.append((nombre, ruta))
        else:
            ruta.unlink(missing_ok=True)
            resultado.omitidos.append(f"{nombre} no es imagen ni video")
        return resultado
    except ErrorDescarga as e:
        log.info("Drive público no alcanzó para %s: %s", archivo_id, e)

    servicio = _servicio_drive(cfg)
    if servicio is None:
        resultado.errores.append(
            f"Drive {archivo_id}: el archivo es privado o pide permiso. "
            "Compartilo con la cuenta de multimedia o corré python main.py --login-drive"
        )
        return resultado
    try:
        return _bajar_drive_api_archivo(servicio, archivo_id, carpeta)
    except Exception as e:
        resultado.errores.append(f"Drive {archivo_id}: {e}")
        return resultado


def _bajar_drive_carpeta(carpeta_id: str, carpeta: Path, cfg: Config) -> ResultadoDescarga:
    resultado = ResultadoDescarga()
    try:
        items = _listar_carpeta_publica(carpeta_id)
        _recorrer_publico(items, carpeta, cfg, resultado, vistos={carpeta_id})
        if not resultado.archivos and not resultado.errores and not resultado.omitidos:
            resultado.omitidos.append(f"La carpeta de Drive {carpeta_id} no tenía imágenes ni videos")
        return resultado
    except ErrorDescarga as e:
        log.info("Drive público no alcanzó para la carpeta %s: %s", carpeta_id, e)

    servicio = _servicio_drive(cfg)
    if servicio is None:
        resultado.errores.append(
            f"Drive carpeta {carpeta_id}: es privada o pide permiso. "
            "Compartila con la cuenta de multimedia o corré python main.py --login-drive"
        )
        return resultado
    try:
        _recorrer_api(servicio, carpeta_id, carpeta, resultado, vistos=set())
    except Exception as e:
        resultado.errores.append(f"Drive carpeta {carpeta_id}: {e}")
        return resultado
    if not resultado.archivos and not resultado.errores and not resultado.omitidos:
        resultado.omitidos.append(f"La carpeta de Drive {carpeta_id} no tenía imágenes ni videos")
    return resultado


def _recorrer_publico(
    items: list[tuple[str, str]],
    carpeta: Path,
    cfg: Config,
    resultado: ResultadoDescarga,
    vistos: set[str],
) -> None:
    for tipo, item_id in items:
        if item_id in vistos:
            continue
        vistos.add(item_id)
        if tipo == "carpeta":
            try:
                hijos = _listar_carpeta_publica(item_id)
            except ErrorDescarga as e:
                resultado.errores.append(f"Drive subcarpeta {item_id}: {e}")
                continue
            _recorrer_publico(hijos, carpeta, cfg, resultado, vistos)
            continue
        parcial = _bajar_drive_archivo(item_id, carpeta, cfg)
        resultado.archivos.extend(parcial.archivos)
        resultado.errores.extend(parcial.errores)
        resultado.omitidos.extend(parcial.omitidos)


def _recorrer_api(servicio, carpeta_id: str, carpeta: Path, resultado: ResultadoDescarga, vistos: set[str]) -> None:
    if carpeta_id in vistos:
        return
    vistos.add(carpeta_id)
    for item in _listar_api(servicio, carpeta_id):
        mime = item.get("mimeType") or ""
        item_id = item["id"]
        nombre = item.get("name") or item_id
        if mime == _MIME_ATAJO:
            detalle = item.get("shortcutDetails") or {}
            item_id = detalle.get("targetId") or ""
            mime = detalle.get("targetMimeType") or ""
            if not item_id:
                resultado.omitidos.append(f"{nombre} es un acceso directo sin destino")
                continue
        if mime == _MIME_CARPETA:
            _recorrer_api(servicio, item_id, carpeta, resultado, vistos)
            continue
        if mime.startswith(_MIME_NATIVO):
            resultado.omitidos.append(f"{nombre} es un documento de Google, no una imagen ni un video")
            continue
        if not _es_medio(nombre, mime):
            resultado.omitidos.append(f"{nombre} no es imagen ni video")
            continue
        try:
            ruta = _descargar_api(servicio, item_id, carpeta, nombre)
            resultado.archivos.append((nombre, ruta))
        except Exception as e:
            resultado.errores.append(f"{nombre}: {e}")


def _bajar_drive_api_archivo(servicio, archivo_id: str, carpeta: Path) -> ResultadoDescarga:
    resultado = ResultadoDescarga()
    meta = servicio.files().get(
        fileId=archivo_id,
        fields="id,name,mimeType,shortcutDetails",
        supportsAllDrives=True,
    ).execute()
    mime = meta.get("mimeType") or ""
    nombre = meta.get("name") or archivo_id
    if mime == _MIME_ATAJO:
        detalle = meta.get("shortcutDetails") or {}
        destino = detalle.get("targetId")
        if not destino:
            resultado.omitidos.append(f"{nombre} es un acceso directo sin destino")
            return resultado
        return _bajar_drive_api_archivo(servicio, destino, carpeta)
    if mime == _MIME_CARPETA:
        _recorrer_api(servicio, archivo_id, carpeta, resultado, vistos=set())
        return resultado
    if mime.startswith(_MIME_NATIVO) or not _es_medio(nombre, mime):
        resultado.omitidos.append(f"{nombre} no es imagen ni video")
        return resultado
    ruta = _descargar_api(servicio, archivo_id, carpeta, nombre)
    resultado.archivos.append((nombre, ruta))
    return resultado


def _listar_api(servicio, carpeta_id: str) -> list[dict]:
    items: list[dict] = []
    pagina = None
    while True:
        respuesta = servicio.files().list(
            q=f"'{carpeta_id}' in parents and trashed = false",
            fields="nextPageToken, files(id, name, mimeType, shortcutDetails)",
            pageToken=pagina,
            pageSize=100,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        ).execute()
        items.extend(respuesta.get("files") or [])
        pagina = respuesta.get("nextPageToken")
        if not pagina:
            return items


def _descargar_api(servicio, archivo_id: str, carpeta: Path, nombre: str) -> Path:
    from googleapiclient.http import MediaIoBaseDownload

    destino = _ruta_unica(carpeta, nombre)
    pedido = servicio.files().get_media(fileId=archivo_id, supportsAllDrives=True)
    with destino.open("wb") as fh:
        bajador = MediaIoBaseDownload(fh, pedido)
        terminado = False
        while not terminado:
            _, terminado = bajador.next_chunk()
    if destino.stat().st_size == 0:
        destino.unlink(missing_ok=True)
        raise ErrorDescarga("el archivo bajado quedó vacío")
    return destino


def _servicio_drive(cfg: Config):
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError:
        return None
    if not cfg.drive_token.is_file():
        return None
    try:
        creds = Credentials.from_authorized_user_file(str(cfg.drive_token), SCOPES_DRIVE)
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            cfg.drive_token.write_text(creds.to_json(), encoding="utf-8")
        if not creds.valid:
            return None
        return build("drive", "v3", credentials=creds, cache_discovery=False)
    except Exception as e:
        log.warning("No se pudo usar el login de Drive: %s", e)
        return None


def _descargar_publico(archivo_id: str, carpeta: Path) -> tuple[str, Path, str]:
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    urls = [
        f"https://drive.google.com/uc?export=download&id={archivo_id}",
        f"https://drive.usercontent.google.com/download?id={archivo_id}&export=download&confirm=t",
    ]
    ultimo_error = "no se pudo bajar"
    for url in urls:
        try:
            return _intentar_publico(opener, url, archivo_id, carpeta)
        except ErrorDescarga as e:
            ultimo_error = str(e)
    raise ErrorDescarga(ultimo_error)


def _intentar_publico(opener, url: str, archivo_id: str, carpeta: Path) -> tuple[str, Path, str]:
    respuesta = _abrir(opener, url)
    tipo = (respuesta.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if tipo == "text/html":
        pagina = respuesta.read().decode("utf-8", "replace")
        siguiente = _url_confirmacion(pagina, archivo_id)
        if not siguiente:
            raise ErrorDescarga("Drive pidió iniciar sesión o no permitió la descarga pública")
        respuesta = _abrir(opener, siguiente)
        tipo = (respuesta.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if tipo == "text/html":
            raise ErrorDescarga("Drive pidió iniciar sesión o no permitió la descarga pública")

    nombre = _nombre_desde_headers(respuesta.headers) or f"drive-{archivo_id}"
    destino = _ruta_unica(carpeta, nombre)
    with destino.open("wb") as fh:
        shutil.copyfileobj(respuesta, fh)
    if destino.stat().st_size == 0 or _parece_html(destino):
        destino.unlink(missing_ok=True)
        raise ErrorDescarga("Drive devolvió una página en vez del archivo")
    return nombre, destino, tipo


def _url_confirmacion(pagina: str, archivo_id: str) -> str | None:
    pagina = html.unescape(pagina)
    if "accounts.google.com" in pagina and "ServiceLogin" in pagina:
        return None
    confirm = None
    m = _CONFIRM.search(pagina)
    if m:
        confirm = m.group(1)
    uuid = None
    m_uuid = _UUID.search(pagina)
    if m_uuid:
        uuid = m_uuid.group(1)
    if not confirm and "download-form" not in pagina and "uc-download-link" not in pagina:
        if "You need access" in pagina or "solicitar acceso" in pagina.lower():
            return None
        confirm = "t"
    params = {"id": archivo_id, "export": "download", "confirm": confirm or "t"}
    if uuid:
        params["uuid"] = uuid
    return "https://drive.usercontent.google.com/download?" + urllib.parse.urlencode(params)


def _listar_carpeta_publica(carpeta_id: str) -> list[tuple[str, str]]:
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    url = f"https://drive.google.com/embeddedfolderview?id={carpeta_id}"
    respuesta = _abrir(opener, url)
    pagina = respuesta.read().decode("utf-8", "replace")
    if "accounts.google.com" in pagina and "ServiceLogin" in pagina:
        raise ErrorDescarga("la carpeta no es pública")
    items: list[tuple[str, str]] = []
    vistos: set[str] = set()
    for archivo_id in _ARCHIVO_PUBLICO.findall(pagina):
        if archivo_id not in vistos:
            vistos.add(archivo_id)
            items.append(("archivo", archivo_id))
    for sub_id in _CARPETA_PUBLICA.findall(pagina):
        if sub_id != carpeta_id and sub_id not in vistos:
            vistos.add(sub_id)
            items.append(("carpeta", sub_id))
    if not items and "flip-entry" not in pagina:
        raise ErrorDescarga("no se pudo listar la carpeta pública")
    return items


def _abrir(opener, url: str):
    pedido = urllib.request.Request(url, headers={"User-Agent": _UA})
    try:
        return opener.open(pedido, timeout=120)
    except urllib.error.HTTPError as e:
        raise ErrorDescarga(f"HTTP {e.code}") from e
    except urllib.error.URLError as e:
        raise ErrorDescarga(f"sin conexión: {e.reason}") from e


def _nombre_desde_headers(headers) -> str:
    disposicion = headers.get("Content-Disposition") or ""
    m = _NOMBRE_UTF.search(disposicion)
    if m:
        return urllib.parse.unquote(m.group(1).strip())
    m = _NOMBRE.search(disposicion)
    if m:
        return (m.group(1) or m.group(2) or "").strip().strip('"')
    return ""


def _parece_html(ruta: Path) -> bool:
    inicio = ruta.read_bytes()[:200].lstrip().lower()
    return inicio.startswith(b"<!doctype html") or inicio.startswith(b"<html")


def _es_medio(nombre: str, mime: str) -> bool:
    mime = (mime or "").lower()
    if mime.startswith(("image/", "video/")):
        return True
    if mime in {"application/octet-stream", "binary/octet-stream", ""}:
        return True
    extension = Path(nombre).suffix.lower()
    return extension in {
        ".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp", ".gif",
        ".tif", ".tiff", ".mp4", ".mov", ".avi", ".mkv", ".wmv", ".webm",
        ".m4v", ".mpg", ".mpeg", ".3gp",
    }


def _ruta_unica(carpeta: Path, nombre: str) -> Path:
    base = limpiar_base(nombre)
    extension = Path(nombre).suffix.lower()[:10] or ""
    candidato = carpeta / f"{base}{extension}"
    n = 2
    while candidato.exists():
        candidato = carpeta / f"{base}-{n}{extension}"
        n += 1
    return candidato
