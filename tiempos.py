def texto_duracion(segundos: float | int | None) -> str:
    if not segundos or segundos < 0:
        return "duración desconocida"
    segundos = int(round(segundos))
    if segundos < 60:
        return f"{segundos} s"
    minutos, resto = divmod(segundos, 60)
    if minutos < 60:
        return f"{minutos} min" if resto < 8 else f"{minutos} min {resto} s"
    horas, minutos = divmod(minutos, 60)
    return f"{horas} h {minutos} min"


def texto_transcurrido(segundos: float | int | None) -> str:
    if segundos is None:
        return "0 s"
    segundos = max(0, int(round(segundos)))
    if segundos < 60:
        return f"{segundos} s"
    minutos, resto = divmod(segundos, 60)
    if resto == 0:
        return f"{minutos} min"
    return f"{minutos} min {resto} s"


def texto_espera(segundos: float | int | None) -> str:
    if not segundos or segundos < 1:
        return "unos segundos"
    segundos = int(round(segundos))
    if segundos < 45:
        return f"alrededor de {segundos} s"
    minutos = max(1, round(segundos / 60))
    if minutos == 1:
        return "alrededor de 1 min"
    return f"alrededor de {minutos} min"


def estimar_descarga(duracion: float | None, tamano_bytes: float | int | None) -> float:
    if tamano_bytes and tamano_bytes > 0:
        return max(8, tamano_bytes / 4_000_000)
    if duracion and duracion > 0:
        return max(15, duracion * 0.12)
    return 30


def estimar_recode(duracion: float | None, qsv: bool) -> float:
    if not duracion or duracion <= 0:
        return 60 if qsv else 120
    return max(8, duracion * (0.45 if qsv else 1.1))
