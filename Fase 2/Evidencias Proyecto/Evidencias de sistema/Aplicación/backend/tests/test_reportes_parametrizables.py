"""Reportes parametrizables (CU09), panel con rango y alertas (CU06), bitácora de descargas y filtro por entidad (CU11)."""
import io
import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import text

from app.main import app
from app.modulos.cruce import servicio
from app.modulos.recepcion import api as recepcion_api
from app.modulos.recepcion import procesar_pendientes
from app.modulos.reportes import datasets, panel, tabulares
from app.modulos.reportes.datasets import Filtros, Tabla
from app.modulos.seguridad.permisos import usuario_actual
from app.modulos.seguridad.roles import ANALISTA, AUDITOR, CONSULTA, Usuario
from tests.test_cruce import UTM, agregar_cuenta, casos, informe, periodo  # noqa: F401  (informe es una fixture)
from tests.test_formatos import filas_csv, texto_pdf
from tests.test_recepcion import recibir

HOY = date.today()


@pytest.fixture
def cruzado(conexion_etl, informe):  # noqa: F811
    """El informe 02 procesado, con una cuenta que cubre la deuda del primer deudor, y ya cruzado."""
    (_, rut, monto), *_ = casos(conexion_etl, informe)
    agregar_cuenta(conexion_etl, rut, "CTA-1", monto + 50_000, tipo="Cuenta corriente")
    servicio.fijar_utm(conexion_etl, periodo(conexion_etl, informe), UTM)
    servicio.cruzar_informe(conexion_etl, informe)
    return informe


@pytest.fixture
def cliente(conexion_etl):
    app.dependency_overrides[recepcion_api.obtener_conexion] = lambda: conexion_etl
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def como(rol):
    app.dependency_overrides[usuario_actual] = lambda: Usuario(None, "x", "Persona", rol)


# ------------------------------------------------------------------ los cinco reportes y sus filtros
def test_cada_reporte_devuelve_columnas_y_filas_coherentes(conexion_etl, cruzado):
    for dataset in datasets.DATASETS.values():
        tabla = dataset.consultar(conexion_etl, Filtros(), 50)
        assert tabla.columnas and tabla.total >= len(tabla.filas), dataset.id
        assert tabla.filas or dataset.id == "excepciones", dataset.id   # el informe 02 no trae excepciones
        assert all(len(fila) == len(tabla.columnas) for fila in tabla.filas), dataset.id


def test_el_rango_de_fechas_incluye_los_dos_extremos_y_acota(conexion_etl, cruzado):
    total = datasets.DATASETS["informes"].consultar(conexion_etl, Filtros(), 50).total
    hoy = datasets.DATASETS["informes"].consultar(conexion_etl, Filtros(desde=HOY, hasta=HOY), 50)
    assert hoy.total == total > 0
    futuro = Filtros(desde=HOY + timedelta(days=1))
    pasado = Filtros(hasta=HOY - timedelta(days=1))
    for id_dataset in ("informes", "casos", "cruce", "excepciones", "bitacora"):
        d = datasets.DATASETS[id_dataset]
        assert d.consultar(conexion_etl, futuro, 50).total == 0, id_dataset
    assert datasets.DATASETS["informes"].consultar(conexion_etl, pasado, 50).total == 0


def test_filtros_del_cruce_por_resultado_tipo_de_cuenta_y_tesoreria(conexion_etl, cruzado):
    cruce = datasets.DATASETS["cruce"]
    todos = cruce.consultar(conexion_etl, Filtros(), 500)
    col = {nombre: i for i, nombre in enumerate(todos.columnas)}
    resultados = {fila[col["Resultado"]] for fila in todos.filas}
    assert "Descontado" in resultados and "No descontado" in resultados

    solo = cruce.consultar(conexion_etl, Filtros(resultado="Descontado"), 500)
    assert 0 < solo.total < todos.total and {f[col["Resultado"]] for f in solo.filas} == {"Descontado"}

    con_corriente = cruce.consultar(conexion_etl, Filtros(tipo_cuenta="Cuenta corriente"), 500)
    assert con_corriente.total == 1 and con_corriente.filas[0][col["Monto descontado"]] > 0
    assert cruce.consultar(conexion_etl, Filtros(tipo_cuenta="Cuenta de ahorro"), 500).total == 0

    una_tesoreria = next(f[col["Tesorería"]] for f in todos.filas if f[col["Tesorería"]])
    filtrado = cruce.consultar(conexion_etl, Filtros(tesoreria=una_tesoreria), 500)
    assert 0 < filtrado.total <= todos.total
    assert all(una_tesoreria.lower() in (f[col["Tesorería"]] or "").lower() for f in filtrado.filas)


def test_filtros_de_casos_informes_y_excepciones(conexion_etl, cruzado):
    casos_ds = datasets.DATASETS["casos"]
    fila = casos_ds.consultar(conexion_etl, Filtros(), 1).filas[0]
    por_texto = casos_ds.consultar(conexion_etl, Filtros(texto=fila[2][:6]), 50)   # parte del nombre
    assert por_texto.total >= 1 and any(f[1] == fila[1] for f in por_texto.filas)
    assert casos_ds.consultar(conexion_etl, Filtros(texto="__no_existe__%"), 50).total == 0   # % y _ son literales

    informes_ds = datasets.DATASETS["informes"]
    assert informes_ds.consultar(conexion_etl, Filtros(estado="Procesado"), 50).total >= 1
    assert informes_ds.consultar(conexion_etl, Filtros(estado="Error"), 50).total == 0

    exc = datasets.DATASETS["excepciones"]
    assert exc.consultar(conexion_etl, Filtros(estado="Descartado"), 50).total == 0


def test_reporte_de_excepciones_con_un_informe_que_trae_rechazos(conexion_etl, almacen):
    documento = recibir(conexion_etl, almacen, "04_informe_casos_borde.xlsx").documento
    procesar_pendientes(conexion_etl, almacen)
    exc = datasets.DATASETS["excepciones"]
    tabla = exc.consultar(conexion_etl, Filtros(), 100)
    col = {n: i for i, n in enumerate(tabla.columnas)}
    assert tabla.total > 0 and {f[col["N° informe"]] for f in tabla.filas} == {documento.id_archivo}
    assert {f[col["Estado"]] for f in tabla.filas} == {"Pendiente"} and all(f[col["Motivo"]] for f in tabla.filas)
    assert exc.consultar(conexion_etl, Filtros(estado="Pendiente"), 100).total == tabla.total
    una = tabla.filas[0][col["Nombre"]] or tabla.filas[0][col["Rol / expediente"]]
    assert exc.consultar(conexion_etl, Filtros(texto=str(una)[:5]), 100).total >= 1


def test_la_bitacora_se_filtra_por_texto(conexion_etl, cruzado):
    bit = datasets.DATASETS["bitacora"]
    todos = bit.consultar(conexion_etl, Filtros(), 5000).total
    cruces = bit.consultar(conexion_etl, Filtros(texto="Cruce con Banco"), 50)
    assert 0 < cruces.total < todos and all("Cruce" in f[4] for f in cruces.filas)


# ------------------------------------------------------------------ formatos
def test_los_tres_formatos_de_un_reporte(conexion_etl, cruzado):
    tabla = datasets.DATASETS["cruce"].consultar(conexion_etl, Filtros(), 500)
    filtros = Filtros(resultado="Descontado").descripcion(datasets.DATASETS["cruce"].filtros)

    filas = filas_csv(tabulares.a_csv(tabla))
    assert filas[0] == tabla.columnas and len(filas) == len(tabla.filas) + 1

    libro = load_workbook(io.BytesIO(tabulares.a_xlsx(tabla, "Resultado del cruce", filtros)))
    assert libro.sheetnames == ["Datos", "Parámetros"]
    assert libro["Datos"].max_row == len(tabla.filas) + 1
    parametros = {f[0].value: f[1].value for f in libro["Parámetros"].iter_rows()}
    assert parametros["Filtros"] == "resultado: Descontado" and parametros["Filas exportadas"] == len(tabla.filas)

    texto = texto_pdf(tabulares.a_pdf(tabla, "Resultado del cruce", filtros))
    assert "Resultado del cruce" in texto and "Filtros: resultado: Descontado" in texto


def test_el_pdf_tiene_tope_de_filas_y_los_vacios_se_dicen():
    muchas = Tabla(["A"], [[i] for i in range(tabulares.MAXIMO_FILAS_PDF + 1)], tabulares.MAXIMO_FILAS_PDF + 1)
    with pytest.raises(tabulares.ExportacionInvalida, match="Excel o CSV"):
        tabulares.a_pdf(muchas, "X", "sin filtros")
    assert "No hay datos" in texto_pdf(tabulares.a_pdf(Tabla(["A"], [], 0), "X", "sin filtros"))
    with pytest.raises(tabulares.ExportacionInvalida):
        tabulares.renderizar(Tabla(["A"], [], 0), "docx", "X", "")


def test_las_formulas_no_se_ejecutan_en_excel_ni_csv():
    tabla = Tabla(["Nombre"], [['=HYPERLINK("http://malo.example")']], 1)
    assert filas_csv(tabulares.a_csv(tabla))[1][0].startswith("'=")
    libro = load_workbook(io.BytesIO(tabulares.a_xlsx(tabla, "X", "sin filtros")))
    assert libro["Datos"]["A2"].value.startswith("'=")


# ------------------------------------------------------------------ API
def test_api_catalogo_vista_previa_y_exportacion(cliente, conexion_etl, cruzado):
    ids = [d["id"] for d in cliente.get("/api/reportes/datasets").json()]
    assert ids == ["informes", "casos", "cruce", "excepciones", "bitacora"]

    vista = cliente.get("/api/reportes/datasets/cruce", params={"resultado": "Descontado"}).json()
    assert vista["total"] >= 1 and vista["filtros"] == "resultado: Descontado" and len(vista["filas"]) <= 20
    assert vista["columnas"][0] == "N° informe"

    for formato, tipo in (("csv", "text/csv"), ("xlsx", "spreadsheetml"), ("pdf", "application/pdf")):
        r = cliente.get(f"/api/reportes/datasets/cruce/exportar.{formato}", params={"resultado": "Descontado"})
        assert r.status_code == 200 and tipo in r.headers["content-type"], formato
        assert f"cruce_{HOY:%Y%m%d}.{formato}" in r.headers["content-disposition"]

    assert cliente.get("/api/reportes/datasets/inventado").status_code == 404
    assert cliente.get("/api/reportes/datasets/cruce/exportar.docx").status_code == 404
    assert cliente.get("/api/reportes/datasets/cruce", params={"desde": "2026-12-01", "hasta": "2026-01-01"}).status_code == 422


def test_cada_exportacion_queda_en_la_bitacora(cliente, conexion_etl, cruzado):
    cliente.get("/api/reportes/datasets/casos/exportar.csv", params={"texto": "a"})
    cliente.get(f"/api/reportes/informes/{cruzado}/respuesta-tgr.pdf")
    cliente.get(f"/api/reportes/informes/{cruzado}/avisos-clientes.xlsx")
    filas = conexion_etl.execute(text(
        "SELECT TOP 3 detalle_cambio FROM dbo.Bitacora_Trazabilidad WHERE accion_ejecutada = N'Exportación de reporte' "
        "ORDER BY id_bitacora DESC")).scalars().all()
    avisos, respuesta, casos_ = (json.loads(f) for f in filas)
    assert (casos_["reporte"], casos_["formato"], casos_["filtros"]) == ("casos", "csv", "texto: a")
    assert casos_["filas"] > 0
    assert (respuesta["reporte"], respuesta["formato"], respuesta["id_archivo"]) == ("respuesta-tgr", "pdf", cruzado)
    assert (avisos["reporte"], avisos["formato"]) == ("avisos-clientes", "xlsx")


def test_una_descarga_que_falla_no_deja_registro(cliente, conexion_etl):
    antes = conexion_etl.execute(text("SELECT COUNT(*) FROM dbo.Bitacora_Trazabilidad "
                                      "WHERE accion_ejecutada = N'Exportación de reporte'")).scalar_one()
    assert cliente.get("/api/reportes/informes/999999/respuesta-tgr.csv").status_code == 404
    assert conexion_etl.execute(text("SELECT COUNT(*) FROM dbo.Bitacora_Trazabilidad "
                                     "WHERE accion_ejecutada = N'Exportación de reporte'")).scalar_one() == antes


def test_el_pdf_con_demasiadas_filas_responde_422(cliente, conexion_etl, cruzado, monkeypatch):
    monkeypatch.setattr(tabulares, "MAXIMO_FILAS_PDF", 3)
    assert cliente.get("/api/reportes/datasets/casos/exportar.pdf").status_code == 422
    assert cliente.get("/api/reportes/datasets/casos/exportar.csv").status_code == 200


def test_el_tope_de_filas_de_una_exportacion(cliente, conexion_etl, cruzado, monkeypatch):
    monkeypatch.setattr(datasets, "MAXIMO_FILAS", 2)
    respuesta = cliente.get("/api/reportes/datasets/casos/exportar.csv")
    assert respuesta.status_code == 422 and "acote" in respuesta.json()["detail"]


def test_permisos_de_los_reportes(cliente, conexion_etl, cruzado):
    como(ANALISTA)
    assert [d["id"] for d in cliente.get("/api/reportes/datasets").json()] == ["informes", "casos", "cruce", "excepciones"]
    assert cliente.get("/api/reportes/datasets/bitacora").status_code == 403
    assert cliente.get("/api/reportes/datasets/bitacora/exportar.csv").status_code == 403
    como(AUDITOR)
    assert "bitacora" in [d["id"] for d in cliente.get("/api/reportes/datasets").json()]
    assert cliente.get("/api/reportes/datasets/bitacora/exportar.csv").status_code == 200
    como(CONSULTA)
    assert cliente.get("/api/reportes/datasets").status_code == 403
    assert cliente.get("/api/reportes/datasets/casos").status_code == 403
    assert cliente.get("/api/reportes/datasets/casos/exportar.csv").status_code == 403


# ------------------------------------------------------------------ panel: rango y alertas (CU06)
def test_el_panel_respeta_el_rango_de_fechas(conexion_etl, cruzado):
    todo = panel.indicadores(conexion_etl)
    en_rango = panel.indicadores(conexion_etl, desde=HOY - timedelta(days=1), hasta=HOY)
    assert en_rango["informes"]["total"] == todo["informes"]["total"] > 0
    assert en_rango["cruce"]["casos"] == todo["cruce"]["casos"] > 0

    vacio = panel.indicadores(conexion_etl, desde=HOY + timedelta(days=1))
    assert vacio["informes"]["total"] == 0 and vacio["casos"]["total"] == 0
    assert vacio["cruce"]["casos"] == 0 and vacio["por_mes"] == [] and vacio["ultimos_informes"] == []
    assert vacio["rango"]["desde"] == HOY + timedelta(days=1)


def test_el_panel_avisa_de_lo_que_requiere_atencion(conexion_etl, informe):  # noqa: F811
    # El informe quedó procesado pero sin cruzar (falta la UTM del mes).
    alertas = panel.indicadores(conexion_etl)["alertas"]
    assert any(a["tipo"] == "cruce" and a["enlace"] == "#/cruce" for a in alertas)

    servicio.fijar_utm(conexion_etl, periodo(conexion_etl, informe), UTM)
    servicio.cruzar_informe(conexion_etl, informe)
    assert not any(a["tipo"] == "cruce" for a in panel.indicadores(conexion_etl)["alertas"])


def test_api_del_panel_con_rango(cliente, conexion_etl, cruzado):
    ok = cliente.get("/api/reportes/panel", params={"desde": HOY.isoformat(), "hasta": HOY.isoformat()})
    assert ok.status_code == 200 and ok.json()["informes"]["total"] > 0 and "alertas" in ok.json()
    assert cliente.get("/api/reportes/panel", params={"desde": "2026-12-01", "hasta": "2026-01-01"}).status_code == 422
    como(CONSULTA)
    assert cliente.get("/api/reportes/panel").status_code == 200   # el panel lo ven todos los roles


# ------------------------------------------------------------------ bitácora: filtro por entidad (CU11)
def test_la_auditoria_se_filtra_por_entidad(cliente, conexion_etl, cruzado):
    como(AUDITOR)
    todas = cliente.get("/api/auditoria", params={"limite": 200}).json()
    del_informe = cliente.get("/api/auditoria", params={"entidad": f'"id_archivo": {cruzado}', "limite": 200}).json()
    assert 0 < del_informe["total"] < todas["total"]
    assert all(f'"id_archivo": {cruzado}' in (f["detalle"] or "") for f in del_informe["filas"])
    assert cliente.get("/api/auditoria", params={"entidad": "__nada__%"}).json()["total"] == 0
