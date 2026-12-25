import argparse
import email
import imaplib
import shutil
import time
import uuid
from dataclasses import dataclass, field
from email import policy
from email.message import EmailMessage
from email.utils import parseaddr
from pathlib import Path

from config import RAIZ, Config, cargar_config, remitente_esta_autorizado
from descargar import ErrorDescarga, bajar_enlace, login_drive
from destino import configurar_logs
from enlaces import extraer_enlaces
from nombres import limpiar_base
from notificar import ahora, escribir_estado, notificar
from procesador import Estado, Resultado, procesar_archivo
from procesar_video import ffmpeg_disponible
from tiempos import texto_transcurrido

SERVIDOR_IMAP = "imap.gmail.com"
ETIQUETA_PROCESADOS = "Procesados"
ETIQUETA_RECHAZADOS = "Rechazados"
ETIQUETA_ERRORES = "Con errores"
BUSQUEDA = '"in:inbox is:unread -label:procesados -label:rechazados -label:con-errores"'

log = configurar_logs(RAIZ / "logs")
ARCHIVO_ESTADO = RAIZ / "estado.txt"
ultimo_resultado = "(todavía no llegó ningún mail)"


def _comillas(texto: str) -> str:
    return '"' + texto.replace("\\", "\\\\").replace('"', '\\"') + '"'


def etiquetar(imap: imaplib.IMAP4_SSL, uid: bytes, etiqueta: str, marcar_leido: bool) -> None:
    imap.uid("STORE", uid, "+X-GM-LABELS", f"({_comillas(etiqueta)})")
    if marcar_leido:
        imap.uid("STORE", uid, "+FLAGS", "(\\Seen)")


def extraer_adjuntos(msg: EmailMessage) -> list[tuple[str, bytes]]:
    """Incluye cualquier parte con nombre de archivo o tipo imagen/video."""
    adjuntos: list[tuple[str, bytes]] = []
    for parte in msg.walk():
        if parte.is_multipart():
            continue
        tipo = parte.get_content_type()
        nombre = parte.get_filename()
        if nombre or tipo.startswith(("image/", "video/")):
            datos = parte.get_payload(decode=True)
            if datos:
                extension = "." + tipo.split("/")[-1] if not nombre else ""
                adjuntos.append((nombre or f"adjunto{extension}", datos))
    return adjuntos


def extraer_textos(msg: EmailMessage) -> list[str]:
    textos: list[str] = []
    for parte in msg.walk():
        if parte.is_multipart():
            continue
        if parte.get_content_type() not in ("text/plain", "text/html"):
            continue
        try:
            contenido = parte.get_content()
        except (LookupError, UnicodeDecodeError):
            continue
        if isinstance(contenido, bytes):
            contenido = contenido.decode("utf-8", "replace")
        if contenido:
            textos.append(str(contenido))
    return textos


@dataclass
class ResumenMail:
    imagenes: list[str] = field(default_factory=list)
    videos: list[str] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)
    ignorados: int = 0

    @property
    def ok(self) -> bool:
        return not self.errores and bool(self.imagenes or self.videos)

    def texto(self) -> str:
        partes = []
        if self.imagenes:
            partes.append(f"{len(self.imagenes)} imagen(es): {', '.join(self.imagenes)}")
        if self.videos:
            partes.append(f"{len(self.videos)} video(s): {', '.join(self.videos)}")
        if self.errores:
            partes.append("Falló: " + "; ".join(self.errores))
        if not partes:
            partes.append("El mail no tenía imágenes ni videos para procesar")
        return ". ".join(partes)


def _registrar_resultado(resumen: ResumenMail, nombre: str, resultado: Resultado) -> None:
    if resultado.estado is Estado.PROCESADO:
        destino = resultado.destino
        (resumen.videos if destino.suffix == ".mp4" else resumen.imagenes).append(destino.name)
        log.info("  OK %s -> %s (%s)", nombre, destino, resultado.detalle)
    elif resultado.estado is Estado.IGNORADO:
        resumen.ignorados += 1
        log.info("  Ignorado %s: %s", nombre, resultado.detalle)
    else:
        resumen.errores.append(f"{nombre} ({resultado.detalle})")
        log.error("  %s %s: %s", resultado.estado.value.capitalize(), nombre, resultado.detalle)


def procesar_mail(msg: EmailMessage, cfg: Config) -> ResumenMail:
    """Procesa adjuntos y links de YouTube/Drive de un mail autorizado."""
    adjuntos = extraer_adjuntos(msg)
    enlaces = extraer_enlaces(extraer_textos(msg))
    resumen = ResumenMail()
    inicio_mail = time.perf_counter()
    carpeta_mail = cfg.carpeta_trabajo / f"mail-{uuid.uuid4().hex}"
    carpeta_mail.mkdir(parents=True, exist_ok=True)
    try:
        for nombre, datos in adjuntos:
            temporal = carpeta_mail / f"{limpiar_base(nombre)}{Path(nombre).suffix.lower()[:10]}"
            temporal.write_bytes(datos)
            inicio_adj = time.perf_counter()
            _registrar_resultado(resumen, nombre, procesar_archivo(temporal, nombre, cfg))
            log.info("  Proceso de %s tardó %s", nombre, texto_transcurrido(time.perf_counter() - inicio_adj))

        for enlace in enlaces:
            log.info("  Bajando %s: %s", enlace.tipo.value, enlace.url)
            inicio_link = time.perf_counter()
            try:
                bajado = bajar_enlace(enlace, carpeta_mail, cfg)
            except Exception as e:
                log.exception("  No se pudo bajar %s", enlace.url)
                resumen.errores.append(f"{enlace.url} (error inesperado: {e})")
                continue
            log.info("  Descarga de %s lista en %s", enlace.tipo.value, texto_transcurrido(time.perf_counter() - inicio_link))
            for aviso in bajado.omitidos:
                resumen.ignorados += 1
                log.info("  Omitido %s", aviso)
            for error in bajado.errores:
                resumen.errores.append(error)
                log.error("  %s", error)
            for nombre, ruta in bajado.archivos:
                inicio_proc = time.perf_counter()
                _registrar_resultado(resumen, nombre, procesar_archivo(ruta, nombre, cfg))
                log.info("  Proceso de %s tardó %s", nombre, texto_transcurrido(time.perf_counter() - inicio_proc))
    finally:
        shutil.rmtree(carpeta_mail, ignore_errors=True)

    if not (resumen.imagenes or resumen.videos or resumen.errores):
        log.warning("  El mail no tenía imágenes ni videos para procesar")
    log.info("  Mail listo en %s", texto_transcurrido(time.perf_counter() - inicio_mail))
    return resumen


def revisar_bandeja(cfg: Config) -> None:
    with imaplib.IMAP4_SSL(SERVIDOR_IMAP) as imap:
        imap.login(cfg.gmail_usuario, cfg.gmail_contrasena_app)
        for etiqueta in (ETIQUETA_PROCESADOS, ETIQUETA_RECHAZADOS, ETIQUETA_ERRORES):
            imap.create(_comillas(etiqueta))
        imap.select("INBOX")

        estado, datos = imap.uid("SEARCH", None, "X-GM-RAW", BUSQUEDA)
        if estado != "OK":
            raise imaplib.IMAP4.error(f"La búsqueda falló: {datos}")
        uids = datos[0].split()
        if uids:
            log.info("Mails nuevos: %d", len(uids))

        for uid in uids:
            estado, partes = imap.uid("FETCH", uid, "(BODY.PEEK[])")
            if estado != "OK" or not partes or not isinstance(partes[0], tuple):
                log.error("No se pudo descargar el mail uid=%s", uid.decode())
                continue
            msg = email.message_from_bytes(partes[0][1], policy=policy.default)
            remitente = parseaddr(str(msg.get("From", "")))[1].lower()
            asunto = str(msg.get("Subject", "(sin asunto)"))

            if not remitente_esta_autorizado(remitente, cfg.remitentes_autorizados):
                log.warning("Rechazado mail de %s no autorizado: %s", remitente or "desconocido", asunto)
                etiquetar(imap, uid, ETIQUETA_RECHAZADOS, marcar_leido=False)
                notificar("Mail rechazado", f"{remitente or 'Remitente desconocido'} no está autorizado: {asunto}")
                continue

            log.info("Procesando mail de %s: %s", remitente, asunto)
            notificar("Mail recibido, procesando...", asunto)
            resumen = procesar_mail(msg, cfg)
            etiquetar(imap, uid, ETIQUETA_PROCESADOS if resumen.ok else ETIQUETA_ERRORES, marcar_leido=True)
            log.info("Resumen de '%s': %s", asunto, resumen.texto())
            notificar(
                f"Listo en Holyrics: {asunto}" if resumen.ok else f"Revisar mail: {asunto}",
                resumen.texto(),
            )
            global ultimo_resultado
            ultimo_resultado = f"{ahora()} - '{asunto}': {resumen.texto()}"


def chequeos_iniciales(cfg: Config) -> None:
    if not ffmpeg_disponible(cfg.ffmpeg, cfg.ffprobe):
        log.warning("No se encontró ffmpeg/ffprobe: los videos van a quedar con error hasta instalarlo")
    for carpeta in (cfg.carpeta_imagenes, cfg.carpeta_videos):
        if not carpeta.exists():
            log.warning("La carpeta %s no existe; se va a crear al llegar el primer archivo", carpeta)


def probar_archivos(rutas: list[str]) -> None:
    cfg = cargar_config(requiere_gmail=False)
    chequeos_iniciales(cfg)
    for ruta in map(Path, rutas):
        if not ruta.is_file():
            log.error("No existe: %s", ruta)
            continue
        copia = cfg.carpeta_trabajo / f"prueba-{uuid.uuid4().hex}{ruta.suffix.lower()}"
        copia.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ruta, copia)
        try:
            resultado = procesar_archivo(copia, ruta.name, cfg)
        finally:
            copia.unlink(missing_ok=True)
        log.info("%s: %s %s %s", ruta.name, resultado.estado.value, resultado.detalle, resultado.destino or "")


def main() -> None:
    parser = argparse.ArgumentParser(description="Pasa imágenes y videos del Gmail de multimedia a Holyrics")
    parser.add_argument("--una-vez", action="store_true", help="revisa el mail una sola vez y termina")
    parser.add_argument("--probar", nargs="+", metavar="ARCHIVO", help="procesa archivos locales sin leer el mail")
    parser.add_argument("--login-drive", action="store_true", help="autoriza Google Drive con la cuenta de multimedia")
    args = parser.parse_args()

    if args.probar:
        probar_archivos(args.probar)
        return

    if args.login_drive:
        cfg = cargar_config(requiere_gmail=False)
        try:
            token = login_drive(cfg)
        except ErrorDescarga as e:
            raise SystemExit(str(e)) from e
        log.info("Drive autorizado. Token guardado en %s", token)
        return

    cfg = cargar_config()
    chequeos_iniciales(cfg)
    log.info("Automatización iniciada para %s (cada %ds)", cfg.gmail_usuario, cfg.intervalo_segundos)

    if not args.una_vez:
        notificar("Holyrics multimedia activo", f"Revisando {cfg.gmail_usuario} cada {cfg.intervalo_segundos} s")

    ultimo_error = ""
    while True:
        problema = ""
        try:
            revisar_bandeja(cfg)
        except imaplib.IMAP4.error as e:
            problema = f"Error de Gmail (revisar usuario, contraseña de aplicación e IMAP): {e}"
            log.error(problema)
        except OSError as e:
            problema = f"Sin conexión con Gmail, se reintenta solo: {e}"
            log.error(problema)
        except Exception as e:
            problema = f"Error inesperado revisando el mail: {e}"
            log.exception("Error inesperado revisando el mail")

        # Avisa una sola vez por cada problema nuevo y cuando se recupera, para no spamear.
        if problema and problema != ultimo_error:
            notificar("Problema en la automatización de Holyrics", problema[:250])
        elif not problema and ultimo_error:
            log.info("Conexión con Gmail recuperada")
            notificar("Holyrics multimedia", "Conexión con Gmail recuperada")
        ultimo_error = problema

        escribir_estado(ARCHIVO_ESTADO, [
            "Automatización Holyrics - estado",
            f"Última revisión de Gmail: {ahora()}",
            f"Estado: {'PROBLEMA - ' + problema if problema else 'funcionando bien'}",
            f"Último mail procesado: {ultimo_resultado}",
            f"Revisa cada {cfg.intervalo_segundos} segundos",
        ])
        if args.una_vez:
            break
        time.sleep(cfg.intervalo_segundos)


if __name__ == "__main__":
    main()
