"""Crea los usuarios iniciales de la plataforma (RF09). Se puede ejecutar más de una vez: no repite ni pisa usuarios.

    python scripts/crear_usuarios.py                      # admin + un usuario de ejemplo por rol, clave de demostración
    python scripts/crear_usuarios.py --solo-admin         # solo el administrador
    python scripts/crear_usuarios.py --clave "MiClave2026"  # otra clave para los usuarios que se creen

Requiere haber ejecutado Base de datos/12_seguridad.sql. La clave de demostración es solo para ensayos: cámbiela
(pantalla Usuarios, o `--restablecer admin`) antes de usar la plataforma con datos reales.
"""
import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text  # noqa: E402

from app import bitacora  # noqa: E402
from app.db import engine, transaccion  # noqa: E402
from app.modulos.seguridad import claves  # noqa: E402
from app.modulos.seguridad.roles import ADMINISTRADOR, ANALISTA, AUDITOR, CONSULTA  # noqa: E402

CLAVE_DEMO = "Ttdh2026!"
USUARIOS = [  # usuario, nombre, rol
    ("admin", "Administrador de la plataforma", ADMINISTRADOR),
    ("analista", "Analista de Conciliación (ejemplo)", ANALISTA),
    ("auditor", "Auditor (ejemplo)", AUDITOR),
    ("consulta", "Usuario de consulta (ejemplo)", CONSULTA),
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--solo-admin", action="store_true", help="crear únicamente el administrador")
    parser.add_argument("--clave", help=f"clave de los usuarios nuevos (por defecto la de demostración: {CLAVE_DEMO})")
    parser.add_argument("--pedir-clave", action="store_true", help="pedir la clave por teclado sin mostrarla")
    parser.add_argument("--restablecer", metavar="USUARIO", help="fijar una clave nueva a un usuario que ya existe")
    argumentos = parser.parse_args()

    clave = argumentos.clave or CLAVE_DEMO
    if argumentos.pedir_clave or argumentos.restablecer:
        clave = getpass.getpass("Clave nueva: ")
    claves.validar_politica(clave)

    with engine.connect() as conexion, transaccion(conexion):
        if argumentos.restablecer:
            cambiadas = conexion.execute(text(
                "UPDATE dbo.Usuarios SET clave_hash = :c, intentos_fallidos = 0, bloqueado_hasta = NULL "
                "WHERE usuario_ad = :u AND usuario_ad <> :tecnico"),
                {"c": claves.hashear(clave), "u": argumentos.restablecer, "tecnico": bitacora.USUARIO_SISTEMA}).rowcount
            if not cambiadas:
                print(f"No existe el usuario {argumentos.restablecer!r}.")
                return 1
            print(f"Clave de {argumentos.restablecer!r} actualizada.")
            return 0
        for usuario, nombre, rol in (USUARIOS[:1] if argumentos.solo_admin else USUARIOS):
            existente = conexion.execute(text("SELECT id_usuario, clave_hash FROM dbo.Usuarios WHERE usuario_ad = :u"),
                                         {"u": usuario}).mappings().one_or_none()
            if existente and existente["clave_hash"]:
                print(f"  · {usuario}: ya existe (no se modifica)")
                continue
            id_rol = conexion.execute(text("SELECT id_rol FROM dbo.Roles WHERE nombre_rol = :r"), {"r": rol}).scalar_one()
            if existente:  # usuario sin clave (creado antes del inicio de sesión): se le asigna una
                conexion.execute(text("UPDATE dbo.Usuarios SET clave_hash = :c, activo = 1 WHERE id_usuario = :id"),
                                 {"c": claves.hashear(clave), "id": existente["id_usuario"]})
            else:
                conexion.execute(text(
                    "INSERT INTO dbo.Usuarios (id_rol, usuario_ad, nombre_completo, activo, clave_hash) "
                    "VALUES (:rol, :u, :n, 1, :c)"), {"rol": id_rol, "u": usuario, "n": nombre, "c": claves.hashear(clave)})
            bitacora.registrar(conexion, "Usuario creado", {"usuario": usuario, "rol": rol, "origen": "crear_usuarios.py"})
            print(f"  + {usuario} ({rol})")
    print(f"\nClave de los usuarios nuevos: {'la indicada' if argumentos.clave or argumentos.pedir_clave else CLAVE_DEMO}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
