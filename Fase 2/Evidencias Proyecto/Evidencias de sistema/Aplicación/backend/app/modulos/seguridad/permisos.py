"""Roles y permisos (RF09) y las dependencias de FastAPI que los hacen cumplir en el backend.

Cada endpoint declara el permiso que exige (la tabla está en roles.py). El frontend solo oculta lo que no
corresponde: la decisión real se toma aquí.
"""
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Connection

from ... import bitacora
from ...db import obtener_conexion
from . import servicio
from .roles import PERMISOS, Usuario

esquema = HTTPBearer(auto_error=False, description="Token de sesión devuelto por /api/auth/login")


def usuario_actual(
    credenciales: HTTPAuthorizationCredentials | None = Depends(esquema),
    conexion: Connection = Depends(obtener_conexion),
) -> Usuario:
    """El usuario de la sesión vigente (401 si no hay sesión, expiró o se cerró). Las pruebas la reemplazan."""
    usuario = servicio.usuario_por_token(conexion, credenciales.credentials) if credenciales else None
    if usuario is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Debe iniciar sesión.", headers={"WWW-Authenticate": "Bearer"})
    return usuario


async def _con_sesion(usuario: Usuario = Depends(usuario_actual)) -> Usuario:
    """Deja anotado quién hace la solicitud, para que la bitácora y las revisiones queden a su nombre.

    Es `async` a propósito: así la variable de contexto queda fijada en la tarea de la solicitud y el endpoint
    (que corre en otro hilo con una copia del contexto) la ve.
    """
    bitacora.usuario_en_curso.set(usuario.id_usuario)
    return usuario


def exigir(permiso: str):
    """Dependencia que exige el permiso (403 si el rol no lo tiene) y devuelve el usuario."""
    if permiso not in PERMISOS:
        raise ValueError(f"Permiso desconocido: {permiso}")

    async def dependencia(usuario: Usuario = Depends(_con_sesion)) -> Usuario:
        if not usuario.puede(permiso):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Su rol ({usuario.rol}) no tiene permiso para esta acción.")
        return usuario

    return dependencia
