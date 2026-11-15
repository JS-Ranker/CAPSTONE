"""Comparación histórica entre dos ejecuciones del cruce (RF10).

La TGR reenvía el informe cada mes, así que lo útil es ver qué cambió de un informe al siguiente: qué deudas
aparecieron, cuáles dejaron de venir y a cuáles les cambió el resultado o el monto. Compara el cruce vigente de
cada informe; no modifica nada.

Una deuda es la misma en los dos informes si coinciden el RUT y el ID de demanda (o el rol, si no trae ID). Si una
misma clave aparece varias veces en un informe, se empareja en orden de aparición.
"""
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import Connection, text

from ...db import transaccion
from . import servicio

CAMPOS = (  # lo que se compara de cada deuda: (campo, nombre para mostrar)
    ("resultado", "Resultado"),
    ("monto_solicitado", "Deuda"),
    ("monto_descontado", "Descontado"),
)
METRICAS = ("casos", "clientes", "descontados", "parciales", "no_descontados", "en_revision",
            "monto_solicitado", "monto_descontado")
NUEVO, SALIO, CAMBIO = "Nuevo", "Ya no viene", "Cambió"
_ORDEN = {CAMBIO: 0, NUEVO: 1, SALIO: 2}


class SinCruce(Exception):
    """El informe no tiene cruce con el que comparar."""


def _clave(resultado: dict) -> tuple:
    return resultado["rut"], str(resultado.get("id_demanda") or resultado.get("rol") or "")


def _indexar(resultados: list[dict]) -> dict[tuple, dict]:
    vistos: dict[tuple, int] = defaultdict(int)
    indice = {}
    for r in sorted(resultados, key=lambda r: (str(r.get("fecha_oficio") or ""), r["id_caso"])):
        base = _clave(r)
        indice[base + (vistos[base],)] = r
        vistos[base] += 1
    return indice


def _distinto(antes, despues) -> bool:
    if isinstance(antes, (int, float, Decimal)) and isinstance(despues, (int, float, Decimal)):
        return Decimal(antes) != Decimal(despues)
    return antes != despues


def _foto(r: dict) -> dict:
    return {campo: r[campo] for campo in ("resultado", "monto_solicitado", "saldo_total", "monto_descontado",
                                          "monto_pendiente", "motivo")}


def _fila(tipo: str, r: dict, antes: dict | None, despues: dict | None, cambios: list[dict]) -> dict:
    return {"tipo": tipo, "rut": r["rut"], "dv": r["dv"], "nombre": r.get("nombre"),
            "id_demanda": r.get("id_demanda"), "rol": r.get("rol"), "antes": antes, "despues": despues,
            "cambios": cambios}


def comparar(base: dict, actual: dict) -> dict:
    """Compara dos cruces (como los devuelve `servicio.cruce_del_informe`). `base` es el más antiguo."""
    antes, despues = _indexar(base["resultados"]), _indexar(actual["resultados"])
    filas, sin_cambios = [], 0
    for clave, r in despues.items():
        previo = antes.get(clave)
        if previo is None:
            filas.append(_fila(NUEVO, r, None, _foto(r), []))
            continue
        cambios = [{"campo": campo, "nombre": nombre, "antes": previo[campo], "despues": r[campo]}
                   for campo, nombre in CAMPOS if _distinto(previo[campo], r[campo])]
        if cambios:
            filas.append(_fila(CAMBIO, r, _foto(previo), _foto(r), cambios))
        else:
            sin_cambios += 1
    for clave, r in antes.items():
        if clave not in despues:
            filas.append(_fila(SALIO, r, _foto(r), None, []))
    filas.sort(key=lambda f: (_ORDEN[f["tipo"]], f["rut"], str(f["id_demanda"] or f["rol"] or "")))

    def resumen(cruce: dict) -> dict:
        return {"id_archivo": cruce["id_archivo"], "id_ejecucion": cruce["id_ejecucion"], "periodo": cruce["periodo"],
                "fecha": cruce["fecha"], "valor_utm": cruce["valor_utm"], "nombre_archivo": cruce.get("nombre_archivo")}

    return {
        "base": resumen(base),
        "actual": resumen(actual),
        "indicadores": [{"metrica": m, "base": base[m], "actual": actual[m], "diferencia": actual[m] - base[m]}
                        for m in METRICAS],
        "resumen": {
            "nuevos": sum(f["tipo"] == NUEVO for f in filas),
            "salieron": sum(f["tipo"] == SALIO for f in filas),
            "cambiaron": sum(f["tipo"] == CAMBIO for f in filas),
            "cambiaron_resultado": sum(any(c["campo"] == "resultado" for c in f["cambios"]) for f in filas),
            "sin_cambios": sin_cambios,
        },
        "filas": filas,
    }


def informe_anterior(conexion: Connection, id_archivo: int) -> int | None:
    """El informe cruzado justo antes que éste (por fecha de su cruce vigente), distinto de él."""
    with transaccion(conexion):
        return conexion.execute(text(
            "SELECT TOP 1 e.id_archivo FROM cruce.ejecuciones e "
            "WHERE e.id_archivo <> :id "
            "AND e.id_ejecucion = (SELECT MAX(x.id_ejecucion) FROM cruce.ejecuciones x WHERE x.id_archivo = e.id_archivo) "
            "AND e.id_ejecucion < (SELECT MAX(y.id_ejecucion) FROM cruce.ejecuciones y WHERE y.id_archivo = :id) "
            "ORDER BY e.id_ejecucion DESC"), {"id": id_archivo}).scalar_one_or_none()


def _cruce(conexion: Connection, id_archivo: int) -> dict:
    cruce = servicio.cruce_del_informe(conexion, id_archivo)
    if cruce is None:
        raise SinCruce(f"El informe #{id_archivo} aún no se ha cruzado.")
    with transaccion(conexion):
        cruce["nombre_archivo"] = conexion.execute(
            text("SELECT nombre_archivo FROM dbo.Archivos_TGR WHERE id_archivo = :id"), {"id": id_archivo}).scalar_one_or_none()
    return cruce


def comparar_informes(conexion: Connection, id_actual: int, id_base: int | None = None) -> dict:
    """Compara el cruce de `id_actual` con el de `id_base` o, si no se indica, con el del informe anterior."""
    if id_base == id_actual:
        raise servicio.CruceNoPosible("Elija un informe distinto para comparar.")
    actual = _cruce(conexion, id_actual)
    if id_base is None:
        id_base = informe_anterior(conexion, id_actual)
        if id_base is None:
            raise servicio.CruceNoPosible("No hay un informe cruzado anterior con el que comparar.")
    return comparar(_cruce(conexion, id_base), actual)
