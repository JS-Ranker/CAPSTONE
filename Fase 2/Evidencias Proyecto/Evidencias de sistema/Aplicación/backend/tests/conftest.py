"""Fixtures compartidas. Las pruebas que usan la base de datos corren dentro de una transacción que se revierte
al final, así no dejan datos en SQL Server (la Bitácora de Trazabilidad no permite borrar filas)."""
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.config import BACKEND_DIR
from app.db import engine
from app.modulos.cruce import utm_oficial
from tests.fabrica_informes import CARPETA_SALIDA, generar

# Informes con tabla (varios deudores por archivo) para probar la lógica de tablas, el ETL y la IA. No son los
# documentos del banco (esos están en data/simulados): se escriben en la caché de pytest la primera vez.
SIMULADOS = CARPETA_SALIDA
if not (SIMULADOS / "manifiesto.json").is_file():
    generar(SIMULADOS, semilla=2026)
# En orden de borrado (las hijas primero). Son de los scripts de Tomás y de 06_etl.sql, 07_revisiones.sql, 09_ia.sql
# y 10_cruce.sql.
TABLAS_ETL = ("cruce.descuentos", "cruce.resultados", "cruce.ejecuciones", "cruce.utm", "banco.cuentas", "ia.reglas", "ia.insights", "ia.analisis", "etl.revisiones_documento", "etl.extraccion_filas", "etl.extracciones", "etl.revisiones", "etl.resultados", "etl.ejecuciones",
              "core.casos_tgr", "stg.casos_tgr")


@pytest.fixture(autouse=True)
def sin_red_para_la_utm(monkeypatch):
    """Ninguna prueba consulta la UTM en internet; las que la necesitan reemplazan `consultar` por un valor fijo."""
    def sin_fuente(periodo):
        raise utm_oficial.UtmNoDisponible("Fuente de la UTM desactivada en las pruebas.")
    monkeypatch.setattr(utm_oficial, "consultar", sin_fuente)


@pytest.fixture(autouse=True)
def sesion_de_administrador(request):
    """Las pruebas de los módulos corren con una sesión de administrador, salvo `test_seguridad.py`, que prueba
    justamente el inicio de sesión y los permisos. La acción queda a nombre del usuario técnico (id nulo)."""
    from app.main import app
    from app.modulos.seguridad.permisos import usuario_actual
    from app.modulos.seguridad.roles import ADMINISTRADOR, Usuario

    if request.module.__name__.endswith("test_seguridad"):
        yield
        return
    app.dependency_overrides[usuario_actual] = lambda: Usuario(None, "pruebas", "Pruebas automáticas", ADMINISTRADOR)
    yield
    app.dependency_overrides.pop(usuario_actual, None)


@pytest.fixture
def conexion():
    """Conexión a SQL Server en una transacción que se revierte. Se omite la prueba si no hay base de datos."""
    try:
        conexion = engine.connect()
    except SQLAlchemyError:
        pytest.skip("SQL Server no disponible (scripts de 'Base de datos' sin ejecutar)")
    transaccion = conexion.begin()
    try:
        columnas = conexion.execute(text("SELECT COL_LENGTH('dbo.Archivos_TGR', 'hash_sha256')")).scalar_one()
        if columnas is None:
            pytest.skip("Falta ejecutar 'Base de datos/04_recepcion.sql'")
        if conexion.execute(text("SELECT OBJECT_ID('dbo.Remitentes_Autorizados', 'U')")).scalar_one() is None:
            pytest.skip("Falta ejecutar 'Base de datos/05_remitentes.sql'")
        # Cada prueba parte sin archivos ni remitentes, aunque la base de desarrollo ya tenga datos (si no, los
        # simulados se rechazarían como duplicados). El borrado ocurre dentro de la transacción y se revierte.
        # Primero las tablas del ETL (si existen), que apuntan a Archivos_TGR.
        for tabla in TABLAS_ETL:
            if conexion.execute(text("SELECT OBJECT_ID(:tabla, 'U')"), {"tabla": tabla}).scalar_one() is not None:
                conexion.execute(text(f"DELETE FROM {tabla}"))
        for tabla in ("Analisis_IA_Anomalias", "Conciliacion_Banco", "Registros_TGR", "Archivos_TGR",
                      "Remitentes_Autorizados"):
            conexion.execute(text(f"DELETE FROM dbo.{tabla}"))
        yield conexion
    finally:
        transaccion.rollback()
        conexion.close()


@pytest.fixture
def conexion_etl(conexion):
    """Conexión sin casos previos (la fixture `conexion` ya vació stg, core y etl). Se omite si faltan tablas."""
    for tabla in TABLAS_ETL:
        if conexion.execute(text("SELECT OBJECT_ID(:tabla, 'U')"), {"tabla": tabla}).scalar_one() is None:
            pytest.skip(f"Falta la tabla {tabla}: ejecutar creacion_db.sql, recepcion_datos_input.sql, "
                        "creacion_tablas.sql, 06_etl.sql, 07_revisiones.sql, 09_ia.sql y 10_cruce.sql")
    return conexion


@pytest.fixture
def almacen(tmp_path) -> Path:
    return tmp_path / "almacen"


def simulado(nombre: str) -> Path:
    """Ruta de un informe con tabla de la fábrica de pruebas (estructurados/ o no_estructurados/)."""
    for carpeta in ("estructurados", "no_estructurados"):
        ruta = SIMULADOS / carpeta / nombre
        if ruta.is_file():
            return ruta
    raise FileNotFoundError(nombre)
