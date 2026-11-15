"""Endpoints de seguridad (RF09, CU01): inicio y cierre de sesión, usuarios, roles y consulta de la bitácora."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from sqlalchemy import Connection

from ...db import obtener_conexion
from . import servicio
from .permisos import esquema, exigir, usuario_actual
from .roles import Usuario

router = APIRouter(tags=["Seguridad"])


class Credenciales(BaseModel):
    usuario: str = Field(..., min_length=1, max_length=100)
    clave: str = Field(..., min_length=1, max_length=servicio.claves.LARGO_MAXIMO)


class CambioClave(BaseModel):
    actual: str = Field(..., min_length=1, max_length=servicio.claves.LARGO_MAXIMO)
    nueva: str = Field(..., min_length=1, max_length=servicio.claves.LARGO_MAXIMO)


class NuevoUsuario(BaseModel):
    usuario: str = Field(..., max_length=100)
    nombre: str = Field(..., max_length=150)
    rol: str = Field(..., max_length=50)
    clave: str = Field(..., max_length=servicio.claves.LARGO_MAXIMO)


class CambioUsuario(BaseModel):
    nombre: str | None = Field(None, max_length=150)
    rol: str | None = Field(None, max_length=50)
    activo: bool | None = None


class NuevaClave(BaseModel):
    clave: str = Field(..., max_length=servicio.claves.LARGO_MAXIMO)


def _perfil(usuario: Usuario) -> dict:
    return {"usuario": usuario.usuario, "nombre": usuario.nombre, "rol": usuario.rol, "permisos": usuario.permisos}


def _datos_invalidos(exc: Exception) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))


# --- Sesión ---
@router.post("/api/auth/login")
def iniciar_sesion(datos: Credenciales, conexion: Connection = Depends(obtener_conexion)):
    """Abre una sesión (8 horas). Tras 5 intentos fallidos seguidos la cuenta se bloquea 15 minutos."""
    try:
        token, usuario, expira = servicio.iniciar_sesion(conexion, datos.usuario, datos.clave)
    except servicio.CredencialesInvalidas as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario o clave incorrectos.") from exc
    except servicio.CuentaBloqueada as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Demasiados intentos fallidos. Espere {servicio.MINUTOS_BLOQUEO} minutos o pida a un "
                            "administrador que restablezca su clave.") from exc
    return {"token": token, "expira": expira, "usuario": _perfil(usuario)}


@router.post("/api/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def cerrar_sesion(
    credenciales: HTTPAuthorizationCredentials = Depends(esquema),
    usuario: Usuario = Depends(usuario_actual),
    conexion: Connection = Depends(obtener_conexion),
):
    servicio.cerrar_sesion(conexion, credenciales.credentials if credenciales else "", usuario)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/api/auth/yo")
def mi_perfil(usuario: Usuario = Depends(usuario_actual)):
    """Quién es el usuario de la sesión y qué puede hacer (el frontend lo usa para mostrar u ocultar opciones)."""
    return _perfil(usuario)


@router.post("/api/auth/clave", status_code=status.HTTP_204_NO_CONTENT)
def cambiar_mi_clave(
    datos: CambioClave,
    credenciales: HTTPAuthorizationCredentials = Depends(esquema),
    usuario: Usuario = Depends(usuario_actual),
    conexion: Connection = Depends(obtener_conexion),
):
    try:
        servicio.cambiar_clave(conexion, usuario, datos.actual, datos.nueva, credenciales.credentials if credenciales else "")
    except servicio.CredencialesInvalidas as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "La clave actual no es correcta.") from exc
    except servicio.DatosInvalidos as exc:
        raise _datos_invalidos(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Administración de usuarios (solo Administrador) ---
@router.get("/api/roles")
def listar_roles(_: Usuario = Depends(exigir("administrar")), conexion: Connection = Depends(obtener_conexion)):
    return servicio.listar_roles(conexion)


@router.get("/api/usuarios")
def listar_usuarios(_: Usuario = Depends(exigir("administrar")), conexion: Connection = Depends(obtener_conexion)):
    return servicio.listar_usuarios(conexion)


@router.post("/api/usuarios", status_code=status.HTTP_201_CREATED)
def crear_usuario(datos: NuevoUsuario, admin: Usuario = Depends(exigir("administrar")),
                  conexion: Connection = Depends(obtener_conexion)):
    try:
        return servicio.crear_usuario(conexion, datos.usuario, datos.nombre, datos.rol, datos.clave, admin)
    except servicio.DatosInvalidos as exc:
        raise _datos_invalidos(exc) from exc


@router.patch("/api/usuarios/{id_usuario}")
def modificar_usuario(id_usuario: int, datos: CambioUsuario, admin: Usuario = Depends(exigir("administrar")),
                      conexion: Connection = Depends(obtener_conexion)):
    try:
        return servicio.actualizar_usuario(conexion, id_usuario, admin, datos.nombre, datos.rol, datos.activo)
    except servicio.UsuarioNoEncontrado as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except servicio.OperacionNoPermitida as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except servicio.DatosInvalidos as exc:
        raise _datos_invalidos(exc) from exc


@router.post("/api/usuarios/{id_usuario}/clave", status_code=status.HTTP_204_NO_CONTENT)
def restablecer_clave(id_usuario: int, datos: NuevaClave, admin: Usuario = Depends(exigir("administrar")),
                      conexion: Connection = Depends(obtener_conexion)):
    try:
        servicio.restablecer_clave(conexion, id_usuario, datos.clave, admin)
    except servicio.UsuarioNoEncontrado as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except servicio.DatosInvalidos as exc:
        raise _datos_invalidos(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Auditoría (Administrador y Auditor) ---
@router.get("/api/auditoria")
def bitacora_de_trazabilidad(
    usuario: str | None = Query(None, max_length=100),
    accion: str | None = Query(None, max_length=100, description="Texto contenido en la acción"),
    entidad: str | None = Query(None, max_length=100, description="Texto contenido en el detalle (informe, usuario…)"),
    desde: date | None = None,
    hasta: date | None = None,
    limite: int = Query(50, ge=1, le=200),
    desplazamiento: int = Query(0, ge=0),
    _: Usuario = Depends(exigir("auditar")),
    conexion: Connection = Depends(obtener_conexion),
):
    """Bitácora de trazabilidad (RF10): quién hizo qué y cuándo, del más reciente al más antiguo."""
    return servicio.listar_bitacora(conexion, usuario, accion, desde.isoformat() if desde else None,
                                    hasta.isoformat() if hasta else None, limite, desplazamiento, entidad)
