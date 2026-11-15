"""Reportes en CSV y PDF (RF11): la respuesta a la TGR y los avisos a clientes."""
import csv
import io
from datetime import datetime

import pdfplumber
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.modulos.cruce import core_bancario, servicio
from app.modulos.recepcion import api as recepcion_api
from app.modulos.reportes import avisos, formatos
from tests.test_avisos import cruce_de_prueba
from tests.test_informe_tgr import CUENTAS, UTM, datos, resultado  # noqa: F401  (datos es una fixture)
from tests.test_resoluciones import recorrer


def filas_csv(contenido: bytes) -> list[list[str]]:
    assert contenido.startswith(b"\xef\xbb\xbf")  # BOM: Excel en español lo abre en UTF-8
    return list(csv.reader(io.StringIO(contenido.decode("utf-8-sig")), delimiter=";"))


def texto_pdf(contenido: bytes) -> str:
    assert contenido.startswith(b"%PDF")
    with pdfplumber.open(io.BytesIO(contenido)) as pdf:
        return "\n".join(pagina.extract_text() or "" for pagina in pdf.pages)


def test_csv_de_la_respuesta_es_una_tabla_plana(datos):  # noqa: F811
    filas = filas_csv(formatos.respuesta_csv(datos))

    assert filas[0][:3] == ["RUT", "Nombre", "Expediente"] and len(filas) == 5
    primera = dict(zip(filas[0], filas[1], strict=True))
    assert primera["RUT"] == "40.000.001-5" and primera["Resultado"] == "Descontado"
    assert primera["Deuda solicitada"] == "100000" and primera["Monto descontado"] == "100000"   # sin $ ni puntos
    assert primera["Fecha oficio"] == "2026-09-01"
    assert "Cuenta RUT N° 111: $100.000" in primera["Cuentas descontadas"]
    assert all(len(fila) == len(filas[0]) for fila in filas)


def test_el_csv_neutraliza_las_formulas(datos):  # noqa: F811
    datos["cruce"]["resultados"][0]["nombre"] = '=HYPERLINK("http://malo.example","clic")'
    datos["cruce"]["resultados"][1]["motivo"] = "+cmd|' /C calc'!A0"
    filas = filas_csv(formatos.respuesta_csv(datos))
    assert filas[1][1].startswith("'=HYPERLINK") and filas[2][11].startswith("'+cmd")


def test_csv_de_avisos():
    filas = filas_csv(formatos.avisos_csv(avisos.armar_avisos(cruce_de_prueba())))
    assert filas[0][0] == "RUT" and len(filas) == 2
    assert filas[1][3] == "150000" and "Estimado/a ANA PEREZ" in filas[1][6]
    assert len(filas_csv(formatos.avisos_csv([]))) == 1   # solo el encabezado


def test_pdf_de_la_respuesta_trae_resumen_detalle_y_no_procesados(datos):  # noqa: F811
    texto = texto_pdf(formatos.respuesta_pdf(datos))

    assert "Respuesta a la Tesorería General de la República" in texto
    assert "informe_octubre.pdf" in texto and "$70.000" in texto
    assert "Monto a descontar $400.000" in texto
    assert "40.000.001-5" in texto and "ANA PEREZ" in texto and "Bajo 0,5 UTM" in texto
    assert "No procesados" in texto and "PEDRO RIOS" in texto and "El monto es obligatorio" in texto


def test_el_pdf_sin_rechazados_no_trae_esa_seccion(datos):  # noqa: F811
    datos["rechazados"] = []
    assert "No procesados" not in texto_pdf(formatos.respuesta_pdf(datos))


def test_pdf_con_muchos_deudores_pagina_y_repite_el_encabezado(datos):  # noqa: F811
    base = datos["cruce"]["resultados"][0]
    datos["cruce"]["resultados"] = [base | {"rut": str(41_000_000 + i), "nombre": f"CLIENTE NUMERO {i}"} for i in range(150)]
    contenido = formatos.respuesta_pdf(datos)
    with pdfplumber.open(io.BytesIO(contenido)) as pdf:
        assert len(pdf.pages) > 2
        assert "Nombre" in (pdf.pages[2].extract_text() or "")   # el encabezado de la tabla se repite


def test_pdf_de_avisos_y_sin_avisos():
    texto = texto_pdf(formatos.avisos_pdf(avisos.armar_avisos(cruce_de_prueba()), "informe.pdf"))
    assert "Avisos a clientes con descuento" in texto and "Estimado/a ANA PEREZ" in texto and "$150.000" in texto
    assert "no hay avisos" in texto_pdf(formatos.avisos_pdf([], "informe.pdf"))


def test_api_en_csv_y_pdf(conexion_etl, almacen):
    app.dependency_overrides[recepcion_api.obtener_conexion] = lambda: conexion_etl
    try:
        cliente = TestClient(app)
        core_bancario.cargar(conexion_etl, core_bancario.leer(CUENTAS), CUENTAS.name)
        servicio.fijar_utm(conexion_etl, servicio.periodo_de(datetime.now()), UTM)
        id_archivo = recorrer(conexion_etl, almacen, "01_resolucion_pdf_texto.pdf")
        base = f"/api/reportes/informes/{id_archivo}"

        respuesta = cliente.get(f"{base}/respuesta-tgr.csv")
        assert respuesta.status_code == 200 and respuesta.headers["content-type"].startswith("text/csv")
        assert "respuesta_tgr_01_resolucion_pdf_texto.csv" in respuesta.headers["content-disposition"]
        assert len(filas_csv(respuesta.content)) == 2

        respuesta = cliente.get(f"{base}/respuesta-tgr.pdf")
        assert respuesta.status_code == 200 and respuesta.headers["content-type"] == "application/pdf"
        assert "Detalle por deudor" in texto_pdf(respuesta.content)

        assert cliente.get(f"{base}/avisos-clientes.csv").status_code == 200
        assert cliente.get(f"{base}/avisos-clientes.pdf").status_code == 200
        assert cliente.get(f"{base}/avisos-clientes.xlsx").status_code == 200      # el Excel sigue igual

        assert cliente.get(f"{base}/otro-reporte.pdf").status_code == 404
        assert cliente.get(f"{base}/respuesta-tgr.docx").status_code == 404
        assert cliente.get("/api/reportes/informes/999999/respuesta-tgr.pdf").status_code == 404
        sin_cruce = recorrer(conexion_etl, almacen, "17_resolucion_sin_monto.xlsx")
        assert cliente.get(f"/api/reportes/informes/{sin_cruce}/respuesta-tgr.csv").status_code == 409
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("formato", ["csv", "pdf"])
def test_los_formatos_nuevos_tambien_exigen_permiso(conexion_etl, formato):
    from app.modulos.seguridad.permisos import usuario_actual
    from app.modulos.seguridad.roles import CONSULTA, Usuario
    app.dependency_overrides[recepcion_api.obtener_conexion] = lambda: conexion_etl
    app.dependency_overrides[usuario_actual] = lambda: Usuario(None, "c", "Consulta", CONSULTA)
    try:
        assert TestClient(app).get(f"/api/reportes/informes/1/respuesta-tgr.{formato}").status_code == 403
    finally:
        app.dependency_overrides.clear()
