"""Inicio de sesión, sesiones, usuarios y consulta de la bitácora (RF09, RF10, CU01).

Toda consulta va dentro de `with transaccion(...)` (ver db.py). Los intentos fallidos se confirman antes de
levantar el error: si no, el rechazo revertiría el contador de intentos.
"""
import hashlib
import secrets
from datetime import datetime

from sqlalchemy import Connection, text

from ... import bitacora
from ...db import transaccion
from . import claves
from .roles import ADMINISTRADOR, Usuario

HORAS_SESION = 8
MAXIMO_INTENTOS = 5
MINUTOS_BLOQUEO = 15


class CredencialesInvalidas(Exception):
    """Usuario o clave incorrectos (mismo mensaje para ambos casos, para no revelar qué usuarios existen)."""


class CuentaBloqueada(Exception):
    """Demasiados intentos fallidos seguidos."""


class UsuarioNoEncontrado(Exception):
    pass


class OperacionNoPermitida(Exception):
    """La operación dejaría la plataforma sin administrador o toca al usuario técnico."""


class DatosInvalidos(ValueError):
    pass


def _huella(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _usuario(fila) -> Usuario:
    return Usuario(fila["id_usuario"], fila["usuario_ad"], fila["nombre_completo"], fila["nombre_rol"])


# ------------------------------------------------------------------ sesiones
def iniciar_sesion(conexion: Connection, usuario: str, clave: str) -> tuple[str, Usuario, datetime]:
    """Verifica las credenciales y abre una sesión. Devuelve (token, usuario, expiración)."""
    resultado = None
    with transaccion(conexion):
        fila = conexion.execute(text(
            "SELECT u.id_usuario, u.usuario_ad, u.nombre_completo, u.activo, u.clave_hash, r.nombre_rol, "
            "CASE WHEN u.bloqueado_hasta > SYSDATETIME() THEN 1 ELSE 0 END AS bloqueado "
            "FROM dbo.Usuarios u JOIN dbo.Roles r ON r.id_rol = u.id_rol WHERE u.usuario_ad = :usuario"
        ), {"usuario": usuario.strip()}).mappings().one_or_none()
        if fila is None or fila["usuario_ad"] == bitacora.USUARIO_SISTEMA:
            claves.verificar(clave, claves.HASH_SENUELO)
            bitacora.registrar(conexion, "Inicio de sesión fallido", {"usuario": usuario.strip()[:100], "motivo": "desconocido"})
            resultado = CredencialesInvalidas()
        elif fila["bloqueado"]:
            bitacora.registrar(conexion, "Inicio de sesión bloqueado", {"usuario": fila["usuario_ad"]}, fila["id_usuario"])
            resultado = CuentaBloqueada()
        elif not fila["activo"] or not claves.verificar(clave, fila["clave_hash"]):
            conexion.execute(text(
                "UPDATE dbo.Usuarios SET bloqueado_hasta = CASE WHEN intentos_fallidos + 1 >= :maximo "
                "THEN DATEADD(MINUTE, :minutos, SYSDATETIME()) ELSE bloqueado_hasta END, "
                "intentos_fallidos = CASE WHEN intentos_fallidos + 1 >= :maximo THEN 0 ELSE intentos_fallidos + 1 END "
                "WHERE id_usuario = :id"
            ), {"maximo": MAXIMO_INTENTOS, "minutos": MINUTOS_BLOQUEO, "id": fila["id_usuario"]})
            bitacora.registrar(conexion, "Inicio de sesión fallido",
                               {"usuario": fila["usuario_ad"], "motivo": "clave" if fila["activo"] else "inactivo"},
                               fila["id_usuario"])
            resultado = CredencialesInvalidas()
        else:
            token = secrets.token_urlsafe(32)
            expira = conexion.execute(text(
                "INSERT INTO dbo.Sesiones (id_usuario, token_hash, expira) OUTPUT INSERTED.expira "
                "VALUES (:id, :huella, DATEADD(HOUR, :horas, SYSDATETIME()))"
            ), {"id": fila["id_usuario"], "huella": _huella(token), "horas": HORAS_SESION}).scalar_one()
            conexion.execute(text(
                "UPDATE dbo.Usuarios SET intentos_fallidos = 0, bloqueado_hasta = NULL, ultimo_acceso = SYSDATETIME() "
                "WHERE id_usuario = :id"), {"id": fila["id_usuario"]})
            bitacora.registrar(conexion, "Inicio de sesión", {"usuario": fila["usuario_ad"]}, fila["id_usuario"])
            resultado = (token, _usuario(fila), expira)
    if isinstance(resultado, Exception):
        raise resultado
    return resultado


def usuario_por_token(conexion: Connection, token: str) -> Usuario | None:
    """El usuario de una sesión vigente (no revocada ni vencida) y activo; si no, None."""
    with transaccion(conexion):
        fila = conexion.execute(text(
            "SELECT u.id_usuario, u.usuario_ad, u.nombre_completo, r.nombre_rol "
            "FROM dbo.Sesiones s JOIN dbo.Usuarios u ON u.id_usuario = s.id_usuario "
            "JOIN dbo.Roles r ON r.id_rol = u.id_rol "
            "WHERE s.token_hash = :huella AND s.revocada IS NULL AND s.expira > SYSDATETIME() AND u.activo = 1"
        ), {"huella": _huella(token)}).mappings().one_or_none()
    return _usuario(fila) if fila else None


def cerrar_sesion(conexion: Connection, token: str, usuario: Usuario) -> None:
    with transaccion(conexion):
        conexion.execute(text("UPDATE dbo.Sesiones SET revocada = SYSDATETIME() "
                              "WHERE token_hash = :huella AND revocada IS NULL"), {"huella": _huella(token)})
        bitacora.registrar(conexion, "Cierre de sesión", {"usuario": usuario.usuario}, usuario.id_usuario)


def _revocar_sesiones(conexion: Connection, id_usuario: int) -> None:
    conexion.execute(text("UPDATE dbo.Sesiones SET revocada = SYSDATETIME() "
                          "WHERE id_usuario = :id AND revocada IS NULL"), {"id": id_usuario})


# ------------------------------------------------------------------ usuarios
_SELECT_USUARIO = (
    "SELECT u.id_usuario, u.usuario_ad AS usuario, u.nombre_completo AS nombre, r.nombre_rol AS rol, u.activo, "
    "u.ultimo_acceso, CASE WHEN u.bloqueado_hasta > SYSDATETIME() THEN 1 ELSE 0 END AS bloqueado, "
    "CASE WHEN u.clave_hash IS NULL THEN 0 ELSE 1 END AS tiene_clave "
    "FROM dbo.Usuarios u JOIN dbo.Roles r ON r.id_rol = u.id_rol "
)


def listar_roles(conexion: Connection) -> list[dict]:
    with transaccion(conexion):
        return [dict(f) for f in conexion.execute(text(
            "SELECT id_rol, nombre_rol AS nombre, descripcion FROM dbo.Roles ORDER BY id_rol")).mappings()]


def listar_usuarios(conexion: Connection) -> list[dict]:
    """Los usuarios de las personas (el usuario técnico de los procesos automáticos no se muestra)."""
    with transaccion(conexion):
        return [dict(f) for f in conexion.execute(
            text(_SELECT_USUARIO + "WHERE u.usuario_ad <> :tecnico ORDER BY u.activo DESC, u.nombre_completo"),
            {"tecnico": bitacora.USUARIO_SISTEMA}).mappings()]


def _id_rol(conexion: Connection, nombre_rol: str) -> int:
    id_rol = conexion.execute(text("SELECT id_rol FROM dbo.Roles WHERE nombre_rol = :n"), {"n": nombre_rol}).scalar_one_or_none()
    if id_rol is None:
        raise DatosInvalidos(f"No existe el rol «{nombre_rol}».")
    return id_rol


def _limpiar_nombre(usuario: str, nombre: str) -> tuple[str, str]:
    usuario, nombre = usuario.strip(), " ".join(nombre.split())
    if not (3 <= len(usuario) <= 100) or not all(c.isalnum() or c in "._-@" for c in usuario):
        raise DatosInvalidos("El usuario debe tener entre 3 y 100 caracteres: letras, números, punto, guion o @.")
    if usuario == bitacora.USUARIO_SISTEMA:
        raise DatosInvalidos("Ese nombre de usuario está reservado.")
    if not 2 <= len(nombre) <= 150:
        raise DatosInvalidos("Ingrese el nombre completo (entre 2 y 150 caracteres).")
    return usuario, nombre


def crear_usuario(conexion: Connection, usuario: str, nombre: str, rol: str, clave: str, creador: Usuario) -> dict:
    usuario, nombre = _limpiar_nombre(usuario, nombre)
    try:
        claves.validar_politica(clave)
    except claves.ClaveInvalida as exc:
        raise DatosInvalidos(str(exc)) from exc
    with transaccion(conexion):
        id_rol = _id_rol(conexion, rol)
        if conexion.execute(text("SELECT 1 FROM dbo.Usuarios WHERE usuario_ad = :u"), {"u": usuario}).first():
            raise DatosInvalidos(f"Ya existe el usuario «{usuario}».")
        id_usuario = conexion.execute(text(
            "INSERT INTO dbo.Usuarios (id_rol, usuario_ad, nombre_completo, activo, clave_hash) "
            "OUTPUT INSERTED.id_usuario VALUES (:rol, :usuario, :nombre, 1, :clave)"
        ), {"rol": id_rol, "usuario": usuario, "nombre": nombre, "clave": claves.hashear(clave)}).scalar_one()
        bitacora.registrar(conexion, "Usuario creado", {"usuario": usuario, "rol": rol}, creador.id_usuario)
        return dict(conexion.execute(text(_SELECT_USUARIO + "WHERE u.id_usuario = :id"), {"id": id_usuario}).mappings().one())


def _administradores_activos(conexion: Connection) -> int:
    return conexion.execute(text(
        "SELECT COUNT(*) FROM dbo.Usuarios u JOIN dbo.Roles r ON r.id_rol = u.id_rol "
        "WHERE r.nombre_rol = :admin AND u.activo = 1 AND u.clave_hash IS NOT NULL"), {"admin": ADMINISTRADOR}).scalar_one()


def _existente(conexion: Connection, id_usuario: int):
    fila = conexion.execute(text(_SELECT_USUARIO + "WHERE u.id_usuario = :id AND u.usuario_ad <> :tecnico"),
                            {"id": id_usuario, "tecnico": bitacora.USUARIO_SISTEMA}).mappings().one_or_none()
    if fila is None:
        raise UsuarioNoEncontrado(f"No existe el usuario #{id_usuario}.")
    return fila


def actualizar_usuario(conexion: Connection, id_usuario: int, editor: Usuario, nombre: str | None = None,
                       rol: str | None = None, activo: bool | None = None) -> dict:
    """Cambia nombre, rol o estado. No deja la plataforma sin administradores ni permite quitarse el acceso."""
    with transaccion(conexion):
        actual = _existente(conexion, id_usuario)
        cambios: dict = {}
        if nombre is not None:
            _, nombre_limpio = _limpiar_nombre(actual["usuario"], nombre)
            if nombre_limpio != actual["nombre"]:
                cambios["nombre"] = nombre_limpio
        if rol is not None and rol != actual["rol"]:
            _id_rol(conexion, rol)
            cambios["rol"] = rol
        if activo is not None and bool(activo) != bool(actual["activo"]):
            cambios["activo"] = bool(activo)
        pierde_admin = actual["rol"] == ADMINISTRADOR and actual["activo"] and (
            cambios.get("rol", ADMINISTRADOR) != ADMINISTRADOR or cambios.get("activo", True) is False)
        if pierde_admin:
            if id_usuario == editor.id_usuario:
                raise OperacionNoPermitida("No puede quitarse a sí mismo el rol de administrador ni desactivarse.")
            if _administradores_activos(conexion) <= 1:
                raise OperacionNoPermitida("Debe quedar al menos un administrador activo.")
        if cambios:
            conexion.execute(text(
                "UPDATE dbo.Usuarios SET nombre_completo = COALESCE(:nombre, nombre_completo), "
                "id_rol = COALESCE(:id_rol, id_rol), activo = COALESCE(:activo, activo) WHERE id_usuario = :id"
            ), {"nombre": cambios.get("nombre"), "id_rol": _id_rol(conexion, cambios["rol"]) if "rol" in cambios else None,
                "activo": int(cambios["activo"]) if "activo" in cambios else None, "id": id_usuario})
            if "rol" in cambios or cambios.get("activo") is False:
                _revocar_sesiones(conexion, id_usuario)  # el rol nuevo o la desactivación rigen de inmediato
            bitacora.registrar(conexion, "Usuario modificado", {"usuario": actual["usuario"], **cambios}, editor.id_usuario)
        return dict(conexion.execute(text(_SELECT_USUARIO + "WHERE u.id_usuario = :id"), {"id": id_usuario}).mappings().one())


def restablecer_clave(conexion: Connection, id_usuario: int, nueva: str, editor: Usuario) -> None:
    """El administrador fija una clave nueva; cierra las sesiones abiertas del usuario y levanta el bloqueo."""
    try:
        claves.validar_politica(nueva)
    except claves.ClaveInvalida as exc:
        raise DatosInvalidos(str(exc)) from exc
    with transaccion(conexion):
        actual = _existente(conexion, id_usuario)
        conexion.execute(text("UPDATE dbo.Usuarios SET clave_hash = :c, intentos_fallidos = 0, bloqueado_hasta = NULL "
                              "WHERE id_usuario = :id"), {"c": claves.hashear(nueva), "id": id_usuario})
        _revocar_sesiones(conexion, id_usuario)
        bitacora.registrar(conexion, "Clave restablecida", {"usuario": actual["usuario"]}, editor.id_usuario)


def cambiar_clave(conexion: Connection, usuario: Usuario, actual: str, nueva: str, token: str) -> None:
    """El propio usuario cambia su clave. Se cierran sus otras sesiones; la actual sigue abierta."""
    try:
        claves.validar_politica(nueva)
    except claves.ClaveInvalida as exc:
        raise DatosInvalidos(str(exc)) from exc
    with transaccion(conexion):
        guardado = conexion.execute(text("SELECT clave_hash FROM dbo.Usuarios WHERE id_usuario = :id"),
                                    {"id": usuario.id_usuario}).scalar_one_or_none()
        if not claves.verificar(actual, guardado):
            raise CredencialesInvalidas()
        conexion.execute(text("UPDATE dbo.Usuarios SET clave_hash = :c WHERE id_usuario = :id"),
                         {"c": claves.hashear(nueva), "id": usuario.id_usuario})
        conexion.execute(text("UPDATE dbo.Sesiones SET revocada = SYSDATETIME() WHERE id_usuario = :id "
                              "AND revocada IS NULL AND token_hash <> :huella"),
                         {"id": usuario.id_usuario, "huella": _huella(token)})
        bitacora.registrar(conexion, "Clave cambiada", {"usuario": usuario.usuario}, usuario.id_usuario)


# ------------------------------------------------------------------ auditoría
def listar_bitacora(conexion: Connection, usuario: str | None, accion: str | None, desde: str | None,
                    hasta: str | None, limite: int, desplazamiento: int, entidad: str | None = None) -> dict:
    """Bitácora de trazabilidad (RF10), del más reciente al más antiguo, con filtros opcionales."""
    filtros, parametros = [], {"limite": limite, "desplazamiento": desplazamiento}
    if usuario:
        filtros.append("u.usuario_ad = :usuario")
        parametros["usuario"] = usuario
    if accion:
        filtros.append("b.accion_ejecutada LIKE :accion")
        parametros["accion"] = f"%{accion}%"
    if entidad:  # la entidad afectada (informe, usuario, insight…) está en el detalle del cambio
        filtros.append("b.detalle_cambio LIKE :entidad")
        parametros["entidad"] = "%" + entidad.replace("[", "[[]").replace("%", "[%]").replace("_", "[_]") + "%"
    if desde:
        filtros.append("b.timestamp_accion >= :desde")
        parametros["desde"] = desde
    if hasta:
        filtros.append("b.timestamp_accion < DATEADD(DAY, 1, CAST(:hasta AS DATE))")
        parametros["hasta"] = hasta
    donde = ("WHERE " + " AND ".join(filtros)) if filtros else ""
    base = "FROM dbo.Bitacora_Trazabilidad b JOIN dbo.Usuarios u ON u.id_usuario = b.id_usuario " + donde
    with transaccion(conexion):
        total = conexion.execute(text(f"SELECT COUNT(*) {base}"), parametros).scalar_one()
        filas = [dict(f) for f in conexion.execute(text(
            "SELECT b.id_bitacora, b.timestamp_accion AS fecha, u.usuario_ad AS usuario, u.nombre_completo AS nombre, "
            f"b.accion_ejecutada AS accion, b.detalle_cambio AS detalle {base} "
            "ORDER BY b.id_bitacora DESC OFFSET :desplazamiento ROWS FETCH NEXT :limite ROWS ONLY"), parametros).mappings()]
    return {"total": total, "filas": filas}
