import html
import re
from dataclasses import dataclass
from enum import Enum
from urllib.parse import parse_qs, unquote, urlparse

_URL = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
_HREF = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_PUNTUACION_FINAL = ".,);]>\"'"

_HOSTS_YOUTUBE = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}
_HOSTS_DRIVE = {
    "drive.google.com",
    "docs.google.com",
}
_HOSTS_REDIRECT = {
    "google.com",
    "www.google.com",
    "google.com.ar",
    "www.google.com.ar",
}


class TipoEnlace(Enum):
    YOUTUBE = "youtube"
    DRIVE_ARCHIVO = "drive_archivo"
    DRIVE_CARPETA = "drive_carpeta"


@dataclass(frozen=True)
class Enlace:
    tipo: TipoEnlace
    url: str
    id: str
    playlist: bool = False


def extraer_enlaces(textos: list[str]) -> list[Enlace]:
    """Saca links de YouTube y Drive de textos planos o HTML, sin repetir."""
    vistos: set[tuple[TipoEnlace, str, bool]] = set()
    resultado: list[Enlace] = []
    for texto in textos:
        for bruto in _urls_de(texto):
            enlace = clasificar_url(bruto)
            if enlace is None:
                continue
            clave = (enlace.tipo, enlace.id, enlace.playlist)
            if clave in vistos:
                continue
            vistos.add(clave)
            resultado.append(enlace)
    return resultado


def clasificar_url(url: str) -> Enlace | None:
    url = _desenvolver(url)
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in _HOSTS_YOUTUBE:
        return _youtube(url, parsed)
    if host in _HOSTS_DRIVE:
        return _drive(url, parsed)
    return None


def _urls_de(texto: str) -> list[str]:
    if not texto:
        return []
    texto = html.unescape(texto)
    encontradas = _HREF.findall(texto)
    encontradas.extend(_URL.findall(texto))
    return [_limpiar_url(u) for u in encontradas if u]


def _limpiar_url(url: str) -> str:
    url = html.unescape(url.strip())
    while url and url[-1] in _PUNTUACION_FINAL:
        url = url[:-1]
    return url


def _query(parsed) -> dict[str, list[str]]:
    return parse_qs(parsed.query, keep_blank_values=False)


def _desenvolver(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in _HOSTS_REDIRECT and parsed.path.rstrip("/") == "/url":
        qs = _query(parsed)
        destino = (qs.get("q") or qs.get("url") or [""])[0]
        if destino:
            return unquote(destino)
    return url


def _youtube(url: str, parsed) -> Enlace | None:
    qs = _query(parsed)
    partes = [p for p in parsed.path.split("/") if p]
    host = (parsed.hostname or "").lower()

    video_id = (qs.get("v") or [""])[0]
    if video_id:
        return Enlace(TipoEnlace.YOUTUBE, f"https://www.youtube.com/watch?v={video_id}", video_id)

    if host.endswith("youtu.be") and partes:
        video_id = partes[0]
        return Enlace(TipoEnlace.YOUTUBE, f"https://www.youtube.com/watch?v={video_id}", video_id)

    if partes and partes[0] in {"shorts", "embed", "live", "v"} and len(partes) >= 2:
        video_id = partes[1]
        return Enlace(TipoEnlace.YOUTUBE, f"https://www.youtube.com/watch?v={video_id}", video_id)

    lista = (qs.get("list") or [""])[0]
    if lista and (parsed.path.rstrip("/").endswith("/playlist") or "list" in qs):
        return Enlace(
            TipoEnlace.YOUTUBE,
            f"https://www.youtube.com/playlist?list={lista}",
            lista,
            playlist=True,
        )
    return None


def _drive(url: str, parsed) -> Enlace | None:
    qs = _query(parsed)
    partes = [p for p in parsed.path.split("/") if p]

    if "folders" in partes:
        idx = partes.index("folders")
        if idx + 1 < len(partes):
            carpeta_id = partes[idx + 1]
            return Enlace(
                TipoEnlace.DRIVE_CARPETA,
                f"https://drive.google.com/drive/folders/{carpeta_id}",
                carpeta_id,
            )

    if "file" in partes and "d" in partes:
        idx = partes.index("d")
        if idx + 1 < len(partes):
            archivo_id = partes[idx + 1]
            return Enlace(
                TipoEnlace.DRIVE_ARCHIVO,
                f"https://drive.google.com/file/d/{archivo_id}/view",
                archivo_id,
            )

    archivo_id = (qs.get("id") or [""])[0]
    if archivo_id:
        if parsed.path.rstrip("/").endswith("folderview") or (qs.get("usp") == ["drive_web"] and "folders" in url):
            return Enlace(
                TipoEnlace.DRIVE_CARPETA,
                f"https://drive.google.com/drive/folders/{archivo_id}",
                archivo_id,
            )
        return Enlace(
            TipoEnlace.DRIVE_ARCHIVO,
            f"https://drive.google.com/file/d/{archivo_id}/view",
            archivo_id,
        )
    return None
