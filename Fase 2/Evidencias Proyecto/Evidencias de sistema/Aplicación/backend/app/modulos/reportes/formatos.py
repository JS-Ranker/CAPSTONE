"""Los mismos reportes en CSV y PDF (RF11): la respuesta a la TGR y los avisos a clientes.

- CSV: una tabla plana para cargarla en otros sistemas. Separador «;», UTF-8 con BOM (así Excel en español lo abre
  bien), montos en pesos sin formato y fechas AAAA-MM-DD. La respuesta trae el Detalle del cruce; el resumen y los
  no procesados van en el Excel y en el PDF.
- PDF: el informe para leer o imprimir, en horizontal.
"""
import csv
import io
from datetime import date, datetime
from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import Connection

from .avisos import armar_avisos, pesos
from .informe_tgr import formatear_rut, recopilar, totales

COLOR_TITULO = colors.HexColor("#1F3864")
_PELIGROSOS = ("=", "+", "-", "@", "\t", "\r")


# ------------------------------------------------------------------ CSV
def _celda(valor) -> str:
    """Texto de una celda. Lo que empieza como fórmula se antepone con ' para que Excel no lo ejecute."""
    if valor is None:
        return ""
    if isinstance(valor, Decimal):
        return str(int(valor)) if valor == valor.to_integral_value() else str(valor)
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    texto = str(valor)
    return "'" + texto if texto.startswith(_PELIGROSOS) else texto


def _csv(encabezados: list[str], filas: list[list]) -> bytes:
    salida = io.StringIO(newline="")
    escritor = csv.writer(salida, delimiter=";", lineterminator="\r\n")
    escritor.writerow(encabezados)
    escritor.writerows([_celda(v) for v in fila] for fila in filas)
    return salida.getvalue().encode("utf-8-sig")


def _cuentas(descuentos: list[dict]) -> str:
    return "; ".join(f"{d['tipo']} N° {d['cuenta']}: {pesos(d['monto'])}" for d in descuentos)


def respuesta_csv(datos: dict) -> bytes:
    encabezados = ["RUT", "Nombre", "Expediente", "ID demanda", "N° resolución", "Fecha oficio", "Deuda solicitada",
                   "Saldo total en el banco", "Monto descontado", "Monto pendiente", "Resultado", "Motivo",
                   "Cuentas descontadas"]
    filas = [[formatear_rut(r["rut"], r["dv"]), r["nombre"], r["rol"], r.get("id_demanda"), r.get("n_resol"),
              r["fecha_oficio"], r["monto_solicitado"], r["saldo_total"], r["monto_descontado"], r["monto_pendiente"],
              r["resultado"], r["motivo"], _cuentas(r["descuentos"])] for r in datos["cruce"]["resultados"]]
    return _csv(encabezados, filas)


def avisos_csv(avisos: list[dict]) -> bytes:
    return _csv(["RUT", "Cliente", "N° resolución", "Monto a retener", "Saldo pendiente de la deuda",
                 "Cuentas afectadas", "Texto del aviso"],
                [[a["rut"], a["nombre"], a["resoluciones"], a["descontado"], a["pendiente"], a["cuentas"], a["texto"]]
                 for a in avisos])


# ------------------------------------------------------------------ PDF
def _estilos() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "titulo": ParagraphStyle("titulo", parent=base["Title"], fontSize=16, textColor=COLOR_TITULO, alignment=0,
                                 spaceAfter=2),
        "sub": ParagraphStyle("sub", parent=base["Normal"], fontSize=9, textColor=colors.HexColor("#666666")),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontSize=11, textColor=COLOR_TITULO, spaceBefore=10,
                             spaceAfter=4),
        "celda": ParagraphStyle("celda", parent=base["Normal"], fontSize=7.5, leading=9),
        "texto": ParagraphStyle("texto", parent=base["Normal"], fontSize=9, leading=12),
        "nota": ParagraphStyle("nota", parent=base["Normal"], fontSize=8, leading=10,
                               textColor=colors.HexColor("#555555")),
    }


def _p(texto, estilo) -> Paragraph:
    return Paragraph(escape("" if texto is None else str(texto)), estilo)


def _tabla(filas: list[list], anchos: list[float], numericas: set[int] = frozenset()) -> Table:
    tabla = Table(filas, colWidths=anchos, repeatRows=1)
    estilo = [
        ("BACKGROUND", (0, 0), (-1, 0), COLOR_TITULO), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, 0), 8),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#BBBBBB")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F6FA")]),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    estilo += [("ALIGN", (c, 0), (c, -1), "RIGHT") for c in numericas]
    tabla.setStyle(TableStyle(estilo))
    return tabla


def _documento(titulo: str, historia: list) -> bytes:
    salida = io.BytesIO()

    def pie(lienzo, doc):
        lienzo.saveState()
        lienzo.setFont("Helvetica", 7.5)
        lienzo.setFillColor(colors.HexColor("#777777"))
        lienzo.drawString(doc.leftMargin, 8 * mm, "TTDH Automation · Banco Genérico")
        lienzo.drawRightString(doc.pagesize[0] - doc.rightMargin, 8 * mm, f"Página {doc.page}")
        lienzo.restoreState()

    SimpleDocTemplate(salida, pagesize=landscape(A4), leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm,
                      bottomMargin=16 * mm, title=titulo, author="TTDH Automation").build(
        historia, onFirstPage=pie, onLaterPages=pie)
    return salida.getvalue()


def respuesta_pdf(datos: dict) -> bytes:
    e, cruce, archivo, total = _estilos(), datos["cruce"], datos["archivo"], totales(datos)
    historia = [
        Paragraph("Respuesta a la Tesorería General de la República", e["titulo"]),
        Paragraph("Banco Genérico · resultado del cruce de los deudores informados", e["sub"]),
        Spacer(1, 6),
        Paragraph(escape(f"Informe recibido: {archivo['nombre_archivo']} · Cruce del "
                         f"{cruce['fecha']:%d-%m-%Y} · UTM {cruce['periodo']}: {pesos(cruce['valor_utm'])} "
                         f"(0,5 UTM = {pesos(cruce['valor_utm'] / 2)})"), e["texto"]),
        Paragraph("Resumen", e["h2"]),
    ]
    indicadores = [
        ("Deudores recibidos", total["recibidos"]), ("Válidos (cargados y cruzados)", total["validos"]),
        ("Inválidos (rechazados al cargar)", total["invalidos"]), ("Clientes de Banco Genérico", total["clientes"]),
        ("Descontados por completo", total["descontados"]), ("Descontados parcialmente", total["parciales"]),
        ("No descontados", total["no_descontados"]), ("En revisión", total["en_revision"]),
        ("Monto solicitado por la TGR", pesos(total["monto_solicitado"])),
        ("Monto a descontar", pesos(total["monto_descontado"])), ("Monto pendiente", pesos(total["monto_pendiente"])),
    ]
    historia.append(_tabla([["Indicador", "Valor"]] + [[_p(r, e["celda"]), _p(v, e["celda"])] for r, v in indicadores],
                           [90 * mm, 45 * mm], {1}))
    historia.append(Spacer(1, 4))
    historia.append(Paragraph(
        "Regla: si el saldo total de las cuentas activas del cliente es menor a 0,5 UTM no se descuenta; si no, se "
        "descuenta lo que alcance a cubrir la deuda. Varias deudas del mismo RUT se cubren de la más antigua a la más "
        "nueva. El sistema solo calcula: el cargo real lo hace el core bancario.", e["nota"]))

    historia.append(Paragraph("Detalle por deudor", e["h2"]))
    filas = [["RUT", "Nombre", "Deuda", "Saldo total", "Descontado", "Pendiente", "Resultado", "Motivo"]]
    for r in cruce["resultados"]:
        filas.append([_p(formatear_rut(r["rut"], r["dv"]), e["celda"]), _p(r["nombre"], e["celda"]),
                      _p(pesos(r["monto_solicitado"] or 0), e["celda"]),
                      _p(pesos(r["saldo_total"]) if r["cliente"] else "—", e["celda"]),
                      _p(pesos(r["monto_descontado"]), e["celda"]), _p(pesos(r["monto_pendiente"]), e["celda"]),
                      _p(r["resultado"], e["celda"]), _p(r["motivo"], e["celda"])])
    if len(filas) == 1:
        historia.append(Paragraph("El cruce no tiene casos.", e["texto"]))
    else:
        historia.append(_tabla(filas, [24 * mm, 46 * mm, 23 * mm, 23 * mm, 23 * mm, 23 * mm, 27 * mm, 65 * mm],
                               {2, 3, 4, 5}))

    if datos["rechazados"]:
        historia.append(Paragraph("No procesados (rechazados al cargar y sin resolver)", e["h2"]))
        filas = [["RUT", "Nombre", "ID demanda", "N° resolución", "Motivo del rechazo"]]
        for r in datos["rechazados"]:
            rut = formatear_rut(r["rut"], r["dv"]) if r["rut"] and r["dv"] else (r["rut"] or "—")
            filas.append([_p(rut, e["celda"]), _p(r["nom_cli"], e["celda"]), _p(r["id_demanda"], e["celda"]),
                          _p(r["n_resol"], e["celda"]), _p(r["motivo"], e["celda"])])
        historia.append(_tabla(filas, [26 * mm, 60 * mm, 28 * mm, 28 * mm, 91 * mm]))
    return _documento("Respuesta a la TGR", historia)


def avisos_pdf(avisos: list[dict], informe: str) -> bytes:
    e = _estilos()
    historia = [Paragraph("Avisos a clientes con descuento", e["titulo"]),
                Paragraph(escape(f"Informe de origen: {informe} · {len(avisos)} aviso(s). El sistema no envía correos: "
                                 "esta lista la despacha el banco por sus canales."), e["sub"]), Spacer(1, 8)]
    if not avisos:
        historia.append(Paragraph("Ningún cliente tiene descuento en este informe: no hay avisos que enviar.", e["texto"]))
    for a in avisos:
        cabecera = _tabla([["RUT", "Cliente", "N° resolución", "Monto a retener", "Saldo pendiente"],
                           [_p(a["rut"], e["celda"]), _p(a["nombre"], e["celda"]), _p(a["resoluciones"], e["celda"]),
                            _p(pesos(a["descontado"]), e["celda"]), _p(pesos(a["pendiente"]), e["celda"])]],
                          [28 * mm, 80 * mm, 45 * mm, 38 * mm, 38 * mm], {3, 4})
        historia.append(KeepTogether([cabecera, Spacer(1, 3), Paragraph(escape(a["texto"]), e["texto"]),
                                      Paragraph(escape(f"Cuentas afectadas: {a['cuentas']}"), e["nota"]),
                                      Spacer(1, 10)]))
    return _documento("Avisos a clientes", historia)


# ------------------------------------------------------------------ nombres y generadores
def _base(datos: dict) -> str:
    return datos["archivo"]["nombre_archivo"].rsplit(".", 1)[0]


def generar_respuesta(conexion: Connection, id_archivo: int, formato: str) -> tuple[bytes, str]:
    datos = recopilar(conexion, id_archivo)
    contenido = respuesta_csv(datos) if formato == "csv" else respuesta_pdf(datos)
    return contenido, f"respuesta_tgr_{_base(datos)}.{formato}"


def generar_avisos(conexion: Connection, id_archivo: int, formato: str) -> tuple[bytes, str]:
    datos = recopilar(conexion, id_archivo)
    avisos = armar_avisos(datos["cruce"])
    contenido = avisos_csv(avisos) if formato == "csv" else avisos_pdf(avisos, datos["archivo"]["nombre_archivo"])
    return contenido, f"avisos_clientes_{_base(datos)}.{formato}"
