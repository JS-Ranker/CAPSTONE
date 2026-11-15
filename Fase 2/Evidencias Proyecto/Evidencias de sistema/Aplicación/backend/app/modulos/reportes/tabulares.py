"""Cualquier tabla de los reportes parametrizables (datasets.py) en CSV, Excel o PDF (CU09 paso 6)."""
import io
from datetime import date, datetime
from decimal import Decimal
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer

from .datasets import Tabla
from .formatos import _csv, _documento, _estilos, _p, _tabla
from .informe_tgr import _encabezado

MAXIMO_FILAS_PDF = 2_000
TIPOS = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}


class ExportacionInvalida(ValueError):
    """El reporte no se puede exportar en ese formato (por ejemplo, demasiadas filas para un PDF)."""


def _texto(valor) -> str:
    """Valor de una celda para leerlo en un PDF."""
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        return valor.strftime("%d-%m-%Y %H:%M")
    if isinstance(valor, date):
        return valor.strftime("%d-%m-%Y")
    if isinstance(valor, (Decimal, float)):
        entero = Decimal(valor).to_integral_value() == Decimal(valor)
        return f"{int(valor):,}".replace(",", ".") if entero else f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if isinstance(valor, int):
        return f"{valor:,}".replace(",", ".") if abs(valor) >= 10_000 else str(valor)
    return str(valor)


def a_csv(tabla: Tabla) -> bytes:
    return _csv(tabla.columnas, tabla.filas)


def a_xlsx(tabla: Tabla, titulo: str, filtros: str) -> bytes:
    libro = Workbook()
    libro.properties.creator = "TTDH Automation"
    hoja = libro.active
    hoja.title = "Datos"
    _encabezado(hoja, 1, tabla.columnas)
    for fila, valores in enumerate(tabla.filas, start=2):
        for columna, valor in enumerate(valores, start=1):
            if isinstance(valor, str) and valor.startswith(("=", "+", "-", "@")):
                valor = "'" + valor  # que Excel no lo ejecute como fórmula
            celda = hoja.cell(fila, columna, valor)
            if isinstance(valor, Decimal):
                celda.number_format = "#,##0" if valor == valor.to_integral_value() else "#,##0.00"
            elif isinstance(valor, datetime):
                celda.number_format = "dd-mm-yyyy hh:mm"
            elif isinstance(valor, date):
                celda.number_format = "dd-mm-yyyy"
            celda.alignment = Alignment(vertical="top", wrap_text=isinstance(valor, str) and len(valor) > 60)
    for columna, encabezado in enumerate(tabla.columnas, start=1):
        largo = max([len(encabezado)] + [len(_texto(f[columna - 1])) for f in tabla.filas[:500]])
        hoja.column_dimensions[get_column_letter(columna)].width = min(max(largo + 2, 10), 60)
    hoja.freeze_panes = "A2"
    hoja.auto_filter.ref = f"A1:{get_column_letter(len(tabla.columnas))}{max(len(tabla.filas) + 1, 2)}"

    parametros = libro.create_sheet("Parámetros")
    for fila, (rotulo, valor) in enumerate([("Reporte", titulo), ("Filtros", filtros),
                                            ("Filas exportadas", len(tabla.filas)), ("Filas que cumplen", tabla.total),
                                            ("Generado", datetime.now())], start=1):
        parametros.cell(fila, 1, rotulo).font = Font(bold=True)
        celda = parametros.cell(fila, 2, valor)
        if isinstance(valor, datetime):
            celda.number_format = "dd-mm-yyyy hh:mm"
    parametros.column_dimensions["A"].width = 20
    parametros.column_dimensions["B"].width = 80
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def a_pdf(tabla: Tabla, titulo: str, filtros: str) -> bytes:
    if len(tabla.filas) > MAXIMO_FILAS_PDF:
        raise ExportacionInvalida(f"El PDF admite hasta {MAXIMO_FILAS_PDF:,} filas y este reporte tiene "
                                  f"{len(tabla.filas):,}: acote los filtros o use Excel o CSV.".replace(",", "."))
    e = _estilos()
    historia = [Paragraph(titulo, e["titulo"]),
                Paragraph(f"Filtros: {escape(filtros)} · {tabla.total} fila(s) · generado el "
                          f"{datetime.now():%d-%m-%Y %H:%M}", e["sub"]), Spacer(1, 8)]
    if not tabla.filas:
        historia.append(Paragraph("No hay datos para los filtros elegidos.", e["texto"]))
        return _documento(titulo, historia)
    # Ancho de cada columna según lo que contiene (con mínimo y máximo), repartido en el ancho útil de la página.
    largos = [min(max(len(c), max(len(_texto(f[i])) for f in tabla.filas[:200])), 40) + 2
              for i, c in enumerate(tabla.columnas)]
    util = 269 * mm
    anchos = [util * largo / sum(largos) for largo in largos]
    filas = [list(tabla.columnas)] + [[_p(_texto(v), e["celda"]) for v in fila] for fila in tabla.filas]
    historia.append(_tabla(filas, anchos))
    return _documento(titulo, historia)


def renderizar(tabla: Tabla, formato: str, titulo: str, filtros: str) -> bytes:
    if formato == "csv":
        return a_csv(tabla)
    if formato == "xlsx":
        return a_xlsx(tabla, titulo, filtros)
    if formato == "pdf":
        return a_pdf(tabla, titulo, filtros)
    raise ExportacionInvalida(f"Formato desconocido: {formato}.")
