from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

try:
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:
    pass

ANCHO, ALTO = 1920, 1080


def medir_imagen(ruta: Path) -> tuple[int, int] | None:
    """Valida por contenido real, no por extensión. Devuelve (ancho, alto) o None si no es imagen."""
    try:
        with Image.open(ruta) as img:
            tamano = img.size
            img.verify()
        return tamano
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        return None


def convertir_imagen(origen: Path, destino_sin_ext: Path) -> Path:
    """Encaja la imagen completa en 1920x1080 con bandas negras. Devuelve la ruta generada."""
    with Image.open(origen) as img:
        formato_original = (img.format or "").upper()
        img.seek(0)
        img = ImageOps.exif_transpose(img)

        if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
            img = img.convert("RGBA")
            fondo = Image.new("RGB", img.size, (0, 0, 0))
            fondo.paste(img, mask=img.getchannel("A"))
            img = fondo
        else:
            img = img.convert("RGB")

        img = ImageOps.contain(img, (ANCHO, ALTO), Image.Resampling.LANCZOS)
        lienzo = Image.new("RGB", (ANCHO, ALTO), (0, 0, 0))
        lienzo.paste(img, ((ANCHO - img.width) // 2, (ALTO - img.height) // 2))

    if formato_original == "PNG":
        salida = destino_sin_ext.with_suffix(".png")
        lienzo.save(salida, "PNG", optimize=True)
    else:
        salida = destino_sin_ext.with_suffix(".jpg")
        lienzo.save(salida, "JPEG", quality=95, subsampling=0)
    return salida
