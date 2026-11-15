"""Indicadores del panel de monitoreo (RF06): lo recibido, lo cargado, lo pendiente de revisar y lo descontado.

Todo se calcula en el momento desde la base. El cruce cuenta solo la ejecución vigente de cada informe (la última),
para que volver a cruzar no duplique montos.

Los indicadores respetan un rango de fechas opcional (CU06 paso 5): recepción del informe, ingreso del caso o fecha
del cruce, según el indicador. Las alertas (CU06 paso 4) son del estado actual y no dependen del rango.
"""
from datetime import date

from sqlalchemy import Connection, text

from ...db import transaccion
from ..excepciones import servicio as excepciones

# Ejecución vigente de cada informe cruzado.
_VIGENTES = ("cruce.ejecuciones e WHERE e.id_ejecucion = "
             "(SELECT MAX(x.id_ejecucion) FROM cruce.ejecuciones x WHERE x.id_archivo = e.id_archivo)")


def _entero(valor) -> int:
    return int(valor or 0)


def _rango(columna: str) -> str:
    """Condición SQL del rango de fechas (extremos incluidos); sin extremos, no filtra."""
    return (f"(CAST(:desde AS DATE) IS NULL OR {columna} >= CAST(:desde AS DATE)) "
            f"AND (CAST(:hasta AS DATE) IS NULL OR {columna} < DATEADD(DAY, 1, CAST(:hasta AS DATE)))")


def alertas(conexion: Connection, pendientes: dict[str, int]) -> list[dict]:
    """Lo que hoy requiere atención del analista, de lo más urgente a lo menos (CU06 paso 4)."""
    with transaccion(conexion):
        ia_altas = conexion.execute(text(
            "SELECT COUNT(*) FROM ia.insights WHERE estado = N'Pendiente' AND nivel = N'Alto'")).scalar_one()
        sin_cruzar = conexion.execute(text(
            "SELECT COUNT(*) FROM dbo.Archivos_TGR a WHERE a.estado_archivo = N'Procesado' "
            "AND NOT EXISTS (SELECT 1 FROM cruce.ejecuciones x WHERE x.id_archivo = a.id_archivo)")).scalar_one()
    por_revisar = pendientes.get("caso", 0) + pendientes.get("rechazo", 0)
    lista = []
    if ia_altas:
        lista.append({"tipo": "ia", "nivel": "alto", "enlace": "#/ia",
                      "mensaje": f"{ia_altas} alerta(s) de IA de nivel Alto sin revisar."})
    if pendientes.get("documento", 0):
        lista.append({"tipo": "extraccion", "nivel": "alto", "enlace": "#/excepciones",
                      "mensaje": f"{pendientes['documento']} informe(s) con error de extracción esperan revisión."})
    if por_revisar:
        lista.append({"tipo": "excepciones", "nivel": "medio", "enlace": "#/excepciones",
                      "mensaje": f"{por_revisar} caso(s) o fila(s) rechazada(s) esperan revisión."})
    if sin_cruzar:
        lista.append({"tipo": "cruce", "nivel": "medio", "enlace": "#/cruce",
                      "mensaje": f"{sin_cruzar} informe(s) procesado(s) aún sin cruzar (¿falta la UTM del mes?)."})
    return lista


def indicadores(conexion: Connection, meses: int = 6, recientes: int = 8, desde: date | None = None,
                hasta: date | None = None) -> dict:
    rango = {"desde": desde, "hasta": hasta}
    with transaccion(conexion):
        estados = {estado: cantidad for estado, cantidad in conexion.execute(
            text("SELECT estado_archivo, COUNT(*) FROM dbo.Archivos_TGR "
                 f"WHERE {_rango('fecha_recepcion')} GROUP BY estado_archivo ORDER BY 2 DESC"), rango)}
        casos = conexion.execute(text(
            "SELECT COUNT(*), SUM(CASE WHEN rev_manual_bit = 1 THEN 1 ELSE 0 END), SUM(monto_solicitado) "
            f"FROM core.casos_tgr WHERE {_rango('fec_ing')}"), rango).one()
        cruce = conexion.execute(text(
            "SELECT COUNT(*), SUM(casos), SUM(clientes), SUM(descontados), SUM(parciales), SUM(no_descontados), "
            f"SUM(en_revision), SUM(monto_solicitado), SUM(monto_descontado) FROM {_VIGENTES} "
            f"AND {_rango('e.fecha')}"), rango).one()
        por_mes = conexion.execute(text(
            f"SELECT TOP (:meses) periodo, COUNT(*) AS informes, SUM(casos) AS casos, SUM(monto_solicitado) AS solicitado, "
            f"SUM(monto_descontado) AS descontado FROM {_VIGENTES} AND {_rango('e.fecha')} "
            "GROUP BY periodo ORDER BY periodo DESC"), {"meses": meses} | rango).mappings().all()
        ultimos = conexion.execute(text(
            "SELECT TOP (:n) a.id_archivo, a.nombre_archivo, a.estado_archivo, a.fecha_recepcion, a.canal_origen, "
            "a.total_registros, c.descontados + c.parciales AS con_descuento, c.monto_descontado "
            "FROM dbo.Archivos_TGR a OUTER APPLY (SELECT TOP 1 * FROM cruce.ejecuciones x "
            f"WHERE x.id_archivo = a.id_archivo ORDER BY x.id_ejecucion DESC) c WHERE {_rango('a.fecha_recepcion')} "
            "ORDER BY a.fecha_recepcion DESC, a.id_archivo DESC"), {"n": recientes} | rango).mappings().all()
        rechazados = conexion.execute(text(
            "SELECT COUNT(*) FROM etl.resultados r JOIN etl.ejecuciones e ON e.id_ejecucion = r.id_ejecucion "
            f"WHERE r.resultado = N'Rechazado' AND {_rango('e.fecha_inicio')}"), rango).scalar_one()
    pendientes = excepciones.listar(conexion, tipo=None, estado=None, buscar=None, limite=1,
                                    desplazamiento=0)["pendientes"]
    return {
        "rango": {"desde": desde, "hasta": hasta},
        "alertas": alertas(conexion, pendientes),
        "informes": {"total": sum(estados.values()), "por_estado": estados},
        "casos": {"total": _entero(casos[0]), "en_revision": _entero(casos[1]), "monto_solicitado": casos[2] or 0,
                  "rechazados_etl": _entero(rechazados)},
        "excepciones_pendientes": pendientes,
        "cruce": {"informes": _entero(cruce[0]), "casos": _entero(cruce[1]), "clientes": _entero(cruce[2]),
                  "descontados": _entero(cruce[3]), "parciales": _entero(cruce[4]),
                  "no_descontados": _entero(cruce[5]), "en_revision": _entero(cruce[6]),
                  "monto_solicitado": cruce[7] or 0, "monto_descontado": cruce[8] or 0},
        "por_mes": [dict(f) for f in reversed(por_mes)],
        "ultimos_informes": [dict(f) for f in ultimos],
    }
