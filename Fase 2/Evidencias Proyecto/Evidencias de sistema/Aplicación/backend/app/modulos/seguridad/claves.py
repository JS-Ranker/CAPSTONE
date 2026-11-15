"""Claves de usuario: se guardan como hash scrypt con sal propia (biblioteca estándar, sin dependencias nuevas)."""
import base64
import hashlib
import hmac
import secrets

LARGO_MINIMO = 8
LARGO_MAXIMO = 128
_N, _R, _P = 2**14, 8, 1  # costo de scrypt (~50 ms): lento para quien adivina, imperceptible al iniciar sesión


class ClaveInvalida(ValueError):
    """La clave no cumple la política mínima."""


def validar_politica(clave: str) -> None:
    if not LARGO_MINIMO <= len(clave) <= LARGO_MAXIMO:
        raise ClaveInvalida(f"La clave debe tener entre {LARGO_MINIMO} y {LARGO_MAXIMO} caracteres.")
    if clave.strip() != clave or clave.isalpha() or clave.isdigit():
        raise ClaveInvalida("La clave debe combinar letras y números (o símbolos) y no empezar ni terminar con espacios.")


def _derivar(clave: str, sal: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(clave.encode("utf-8"), salt=sal, n=n, r=r, p=p, maxmem=64 * 1024 * 1024, dklen=32)


def _b64(datos: bytes) -> str:
    return base64.b64encode(datos).decode("ascii")


def hashear(clave: str) -> str:
    """Formato: scrypt$n$r$p$sal$hash (los parámetros viajan con el hash para poder subir el costo más adelante)."""
    sal = secrets.token_bytes(16)
    return f"scrypt${_N}${_R}${_P}${_b64(sal)}${_b64(_derivar(clave, sal, _N, _R, _P))}"


def verificar(clave: str, guardado: str | None) -> bool:
    """Compara en tiempo constante. Un hash ausente o mal formado nunca coincide."""
    try:
        algoritmo, n, r, p, sal, esperado = (guardado or "").split("$")
        if algoritmo != "scrypt":
            return False
        obtenido = _derivar(clave, base64.b64decode(sal), int(n), int(r), int(p))
        return hmac.compare_digest(obtenido, base64.b64decode(esperado))
    except (ValueError, TypeError):
        return False


# Hash de una clave inexistente: al probar con un usuario que no existe se hace igual el cálculo, para que el
# tiempo de respuesta no delate qué usuarios existen.
HASH_SENUELO = hashear(secrets.token_urlsafe(12))
