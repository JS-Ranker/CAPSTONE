"""Seguridad (RF09, CU01): claves, inicio de sesión, bloqueo, permisos por rol, usuarios y atribución en la bitácora.

Estas pruebas no usan la sesión de administrador automática de conftest.py: inician sesión de verdad.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import obtener_conexion
from app.main import app
from app.modulos.seguridad import claves, servicio
from app.modulos.seguridad.roles import ADMINISTRADOR, ANALISTA, AUDITOR, CONSULTA, PERMISOS, Usuario

CLAVE = "Prueba2026x"
TECNICO = Usuario(None, "pruebas", "Pruebas", ADMINISTRADOR)


# ------------------------------------------------------------------ claves (sin base de datos)
def test_clave_se_guarda_con_hash_y_se_verifica():
    guardado = claves.hashear(CLAVE)
    assert CLAVE not in guardado and guardado.startswith("scrypt$")
    assert claves.verificar(CLAVE, guardado)
    assert not claves.verificar("otra-clave-9", guardado)
    assert claves.hashear(CLAVE) != guardado  # cada hash lleva su propia sal


@pytest.mark.parametrize("guardado", [None, "", "basura", "scrypt$1$2", "md5$a$b$c$d$e", "scrypt$x$y$z$!!$!!"])
def test_hash_ausente_o_mal_formado_nunca_coincide(guardado):
    assert claves.verificar(CLAVE, guardado) is False


@pytest.mark.parametrize("clave", ["corta1", "soloLetrasLargas", "123456789012", " con espacio1 ", "x" * 200])
def test_politica_rechaza_claves_debiles(clave):
    with pytest.raises(claves.ClaveInvalida):
        claves.validar_politica(clave)


def test_matriz_de_permisos():
    assert PERMISOS["administrar"] == {ADMINISTRADOR}
    assert CONSULTA not in PERMISOS["leer"] | PERMISOS["operar"] | PERMISOS["descargar"] | PERMISOS["auditar"]
    assert AUDITOR in PERMISOS["auditar"] and AUDITOR not in PERMISOS["operar"]
    assert ANALISTA in PERMISOS["operar"] and ANALISTA not in PERMISOS["auditar"]
    assert all(rol in PERMISOS["panel"] for rol in (ADMINISTRADOR, ANALISTA, AUDITOR, CONSULTA))


# ------------------------------------------------------------------ con base de datos
@pytest.fixture
def cliente(conexion):
    if conexion.execute(text("SELECT OBJECT_ID('dbo.Sesiones', 'U')")).scalar_one() is None:
        pytest.skip("Falta ejecutar 'Base de datos/12_seguridad.sql'")
    app.dependency_overrides[obtener_conexion] = lambda: conexion
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(obtener_conexion, None)


def crear(conexion, nombre: str, rol: str, clave: str = CLAVE) -> dict:
    return servicio.crear_usuario(conexion, nombre, f"Usuario {nombre}", rol, clave, TECNICO)


def entrar(cliente, usuario: str, clave: str = CLAVE) -> dict:
    respuesta = cliente.post("/api/auth/login", json={"usuario": usuario, "clave": clave})
    assert respuesta.status_code == 200, respuesta.text
    return {"Authorization": f"Bearer {respuesta.json()['token']}"}


def test_inicio_de_sesion_y_perfil(cliente, conexion):
    crear(conexion, "ana.test", ANALISTA)
    respuesta = cliente.post("/api/auth/login", json={"usuario": "ana.test", "clave": CLAVE})
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["usuario"]["rol"] == ANALISTA and "operar" in cuerpo["usuario"]["permisos"]
    assert "auditar" not in cuerpo["usuario"]["permisos"]
    perfil = cliente.get("/api/auth/yo", headers={"Authorization": f"Bearer {cuerpo['token']}"})
    assert perfil.json()["usuario"] == "ana.test"
    huella = conexion.execute(text("SELECT token_hash FROM dbo.Sesiones")).scalars().all()
    assert cuerpo["token"] not in huella and all(len(h) == 64 for h in huella)  # solo se guarda el hash


def test_credenciales_malas_dan_el_mismo_error_exista_o_no_el_usuario(cliente, conexion):
    crear(conexion, "ana.test", ANALISTA)
    clave_mala = cliente.post("/api/auth/login", json={"usuario": "ana.test", "clave": "Incorrecta1"})
    sin_usuario = cliente.post("/api/auth/login", json={"usuario": "no.existe", "clave": CLAVE})
    assert clave_mala.status_code == sin_usuario.status_code == 401
    assert clave_mala.json() == sin_usuario.json()


def test_usuario_tecnico_no_puede_iniciar_sesion(cliente):
    assert cliente.post("/api/auth/login", json={"usuario": "sistema.ttdh", "clave": CLAVE}).status_code == 401


def test_cinco_intentos_fallidos_bloquean_la_cuenta(cliente, conexion):
    crear(conexion, "ana.test", ANALISTA)
    for _ in range(servicio.MAXIMO_INTENTOS):
        assert cliente.post("/api/auth/login", json={"usuario": "ana.test", "clave": "Incorrecta1"}).status_code == 401
    # Bloqueada: ni siquiera la clave correcta entra.
    assert cliente.post("/api/auth/login", json={"usuario": "ana.test", "clave": CLAVE}).status_code == 429
    # El administrador la desbloquea restableciendo la clave.
    admin = crear(conexion, "jefe.test", ADMINISTRADOR)
    cabecera = entrar(cliente, "jefe.test")
    ana = next(u for u in cliente.get("/api/usuarios", headers=cabecera).json() if u["usuario"] == "ana.test")
    assert ana["bloqueado"] == 1
    assert cliente.post(f"/api/usuarios/{ana['id_usuario']}/clave", headers=cabecera, json={"clave": "Nueva2026ab"}).status_code == 204
    assert admin["rol"] == ADMINISTRADOR
    entrar(cliente, "ana.test", "Nueva2026ab")


def test_sin_sesion_los_endpoints_protegidos_responden_401(cliente):
    for metodo, url in (("get", "/api/recepcion/archivos"), ("get", "/api/reportes/panel"), ("get", "/api/casos"),
                        ("post", "/api/etl/archivos/1"), ("get", "/api/auditoria"), ("get", "/api/usuarios")):
        respuesta = getattr(cliente, metodo)(url)
        assert respuesta.status_code == 401, (url, respuesta.status_code)
    assert cliente.get("/api/reportes/panel", headers={"Authorization": "Bearer token-falso"}).status_code == 401
    assert cliente.get("/api/health").status_code == 200  # la verificación de estado sigue siendo pública


# Rol -> (endpoint, método, esperado)
MATRIZ = [
    ("panel", "get", "/api/reportes/panel", {ADMINISTRADOR: 200, ANALISTA: 200, AUDITOR: 200, CONSULTA: 200}),
    ("leer", "get", "/api/recepcion/archivos", {ADMINISTRADOR: 200, ANALISTA: 200, AUDITOR: 200, CONSULTA: 403}),
    ("descargar", "get", "/api/reportes/informes/999999/respuesta-tgr.xlsx",
     {ADMINISTRADOR: 404, ANALISTA: 404, AUDITOR: 404, CONSULTA: 403}),  # 404 = pasó el permiso, no existe el informe
    ("operar", "put", "/api/cruce/utm/2026-11", {ADMINISTRADOR: 200, ANALISTA: 200, AUDITOR: 403, CONSULTA: 403}),
    ("auditar", "get", "/api/auditoria", {ADMINISTRADOR: 200, ANALISTA: 403, AUDITOR: 200, CONSULTA: 403}),
    ("administrar", "get", "/api/usuarios", {ADMINISTRADOR: 200, ANALISTA: 403, AUDITOR: 403, CONSULTA: 403}),
]


@pytest.mark.parametrize("rol", [ADMINISTRADOR, ANALISTA, AUDITOR, CONSULTA])
def test_cada_rol_solo_hace_lo_que_le_corresponde(cliente, conexion, rol):
    crear(conexion, "persona.test", rol)
    cabecera = entrar(cliente, "persona.test")
    for permiso, metodo, url, esperado in MATRIZ:
        cuerpo = {"json": {"valor": 67000}} if metodo == "put" else {}
        respuesta = getattr(cliente, metodo)(url, headers=cabecera, **cuerpo)
        assert respuesta.status_code == esperado[rol], (rol, permiso, url, respuesta.status_code, respuesta.text)


def test_la_accion_queda_a_nombre_de_quien_la_hizo(cliente, conexion):
    ana = crear(conexion, "ana.test", ANALISTA)
    cabecera = entrar(cliente, "ana.test")
    assert cliente.put("/api/cruce/utm/2026-11", headers=cabecera, json={"valor": 67000}).status_code == 200
    quien = conexion.execute(text(
        "SELECT TOP 1 b.id_usuario FROM dbo.Bitacora_Trazabilidad b WHERE b.accion_ejecutada = N'UTM actualizada' "
        "ORDER BY b.id_bitacora DESC")).scalar_one()
    assert quien == ana["id_usuario"]


def test_cerrar_sesion_invalida_el_token(cliente, conexion):
    crear(conexion, "ana.test", ANALISTA)
    cabecera = entrar(cliente, "ana.test")
    assert cliente.get("/api/auth/yo", headers=cabecera).status_code == 200
    assert cliente.post("/api/auth/logout", headers=cabecera).status_code == 204
    assert cliente.get("/api/auth/yo", headers=cabecera).status_code == 401


def test_sesion_vencida_no_sirve(cliente, conexion):
    crear(conexion, "ana.test", ANALISTA)
    cabecera = entrar(cliente, "ana.test")
    conexion.execute(text("UPDATE dbo.Sesiones SET expira = DATEADD(MINUTE, -1, SYSDATETIME())"))
    assert cliente.get("/api/auth/yo", headers=cabecera).status_code == 401


def test_desactivar_un_usuario_corta_su_sesion(cliente, conexion):
    ana = crear(conexion, "ana.test", ANALISTA)
    crear(conexion, "jefe.test", ADMINISTRADOR)
    de_ana, del_jefe = entrar(cliente, "ana.test"), entrar(cliente, "jefe.test")
    respuesta = cliente.patch(f"/api/usuarios/{ana['id_usuario']}", headers=del_jefe, json={"activo": False})
    assert respuesta.status_code == 200 and respuesta.json()["activo"] is False
    assert cliente.get("/api/auth/yo", headers=de_ana).status_code == 401
    assert cliente.post("/api/auth/login", json={"usuario": "ana.test", "clave": CLAVE}).status_code == 401


def test_cambiar_el_rol_rige_de_inmediato(cliente, conexion):
    ana = crear(conexion, "ana.test", ANALISTA)
    crear(conexion, "jefe.test", ADMINISTRADOR)
    del_jefe = entrar(cliente, "jefe.test")
    assert cliente.patch(f"/api/usuarios/{ana['id_usuario']}", headers=del_jefe, json={"rol": CONSULTA}).status_code == 200
    assert cliente.get("/api/recepcion/archivos", headers=entrar(cliente, "ana.test")).status_code == 403


def test_no_se_puede_dejar_la_plataforma_sin_administrador(cliente, conexion):
    conexion.execute(text(  # solo debe quedar el administrador de la prueba
        "UPDATE u SET activo = 0 FROM dbo.Usuarios u JOIN dbo.Roles r ON r.id_rol = u.id_rol "
        "WHERE r.nombre_rol = :a AND u.usuario_ad <> N'sistema.ttdh'"), {"a": ADMINISTRADOR})
    jefe = crear(conexion, "jefe.test", ADMINISTRADOR)
    cabecera = entrar(cliente, "jefe.test")
    mismo = f"/api/usuarios/{jefe['id_usuario']}"
    assert cliente.patch(mismo, headers=cabecera, json={"activo": False}).status_code == 409
    assert cliente.patch(mismo, headers=cabecera, json={"rol": CONSULTA}).status_code == 409
    # Con otro administrador activo, el primero puede degradar al segundo, pero no a sí mismo.
    otro = crear(conexion, "otro.test", ADMINISTRADOR)
    assert cliente.patch(f"/api/usuarios/{otro['id_usuario']}", headers=cabecera, json={"rol": ANALISTA}).status_code == 200
    assert cliente.patch(mismo, headers=cabecera, json={"rol": ANALISTA}).status_code == 409


def test_crear_usuarios_valida_los_datos(cliente, conexion):
    crear(conexion, "jefe.test", ADMINISTRADOR)
    cabecera = entrar(cliente, "jefe.test")
    base = {"usuario": "nuevo.test", "nombre": "Nuevo Usuario", "rol": AUDITOR, "clave": CLAVE}
    assert cliente.post("/api/usuarios", headers=cabecera, json=base).status_code == 201
    assert cliente.post("/api/usuarios", headers=cabecera, json=base).status_code == 422                      # repetido
    assert cliente.post("/api/usuarios", headers=cabecera, json=base | {"usuario": "otro", "rol": "Inventado"}).status_code == 422
    assert cliente.post("/api/usuarios", headers=cabecera, json=base | {"usuario": "otro2", "clave": "debil"}).status_code == 422
    assert cliente.post("/api/usuarios", headers=cabecera, json=base | {"usuario": "sistema.ttdh"}).status_code == 422
    assert cliente.post("/api/usuarios", headers=cabecera, json=base | {"usuario": "con espacio"}).status_code == 422
    nombres = [u["usuario"] for u in cliente.get("/api/usuarios", headers=cabecera).json()]
    assert "sistema.ttdh" not in nombres and "nuevo.test" in nombres
    assert "clave_hash" not in cliente.get("/api/usuarios", headers=cabecera).text


def test_cambiar_la_propia_clave_cierra_las_otras_sesiones(cliente, conexion):
    crear(conexion, "ana.test", ANALISTA)
    primera, segunda = entrar(cliente, "ana.test"), entrar(cliente, "ana.test")
    mala = cliente.post("/api/auth/clave", headers=segunda, json={"actual": "Incorrecta1", "nueva": "Nueva2026ab"})
    assert mala.status_code == 422
    assert cliente.post("/api/auth/clave", headers=segunda, json={"actual": CLAVE, "nueva": "Nueva2026ab"}).status_code == 204
    assert cliente.get("/api/auth/yo", headers=primera).status_code == 401
    assert cliente.get("/api/auth/yo", headers=segunda).status_code == 200
    entrar(cliente, "ana.test", "Nueva2026ab")


def test_la_auditoria_muestra_los_accesos_con_filtros(cliente, conexion):
    crear(conexion, "jefe.test", ADMINISTRADOR)
    cabecera = entrar(cliente, "jefe.test")
    cliente.post("/api/auth/login", json={"usuario": "jefe.test", "clave": "Incorrecta1"})
    respuesta = cliente.get("/api/auditoria", headers=cabecera, params={"usuario": "jefe.test", "accion": "Inicio de sesión"})
    assert respuesta.status_code == 200
    acciones = {f["accion"] for f in respuesta.json()["filas"]}
    assert {"Inicio de sesión", "Inicio de sesión fallido"} <= acciones
    assert all(f["usuario"] == "jefe.test" for f in respuesta.json()["filas"])
