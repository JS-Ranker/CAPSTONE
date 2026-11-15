"""Endpoints de reportes (RF06, RF07, RF11; CU06, CU07, CU09).

- Panel de monitoreo, con rango de fechas opcional y alertas.
- Respuesta a la TGR y avisos a clientes de un informe, en Excel, CSV o PDF.
- Reportes parametrizables (informes, casos, cruce, excepciones, bitácora): catálogo, vista previa y exportación.

Cada descarga queda en la bitácora de trazabilidad con quién la hizo y qué pidió (CU07 paso 6, CU09 paso 7).

Permisos (RF09): el panel lo ven todos los roles ("panel"); las descargas exigen "descargar" y la bitácora, además,
"auditar".
"""
from collections.abc import Callable
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import Connection

from ... import bitacora
from ...db import transaccion
from ..recepcion.api import obtener_conexion
from ..seguridad.permisos import exigir
from ..seguridad.roles import Usuario
from . import avisos, datasets, formatos, informe_tgr, tabulares
from .panel import indicadores

router = APIRouter(prefix="/api/reportes", tags=["Reportes"])
TIPO_EXCEL = tabulares.TIPOS["xlsx"]
TIPOS = {"csv": tabulares.TIPOS["csv"], "pdf": tabulares.TIPOS["pdf"]}
GENERADORES = {"respuesta-tgr": formatos.generar_respuesta, "avisos-clientes": formatos.generar_avisos}


def _registrar_descarga(conexion: Connection, detalle: dict) -> None:
    with transaccion(conexion):
        bitacora.registrar(conexion, "Exportación de reporte", detalle)


def _descarga(generar: Callable[[Connection, int], tuple[bytes, str]], conexion: Connection, id_archivo: int,
              tipo: str = TIPO_EXCEL, reporte: str = ""):
    try:
        contenido, nombre = generar(conexion, id_archivo)
    except informe_tgr.InformeNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except informe_tgr.SinCruce as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    _registrar_descarga(conexion, {"reporte": reporte, "formato": nombre.rsplit(".", 1)[-1], "id_archivo": id_archivo,
                                   "archivo": nombre})
    return Response(contenido, media_type=tipo,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(nombre)}"})


def _rango(desde: date | None, hasta: date | None) -> None:
    if desde and hasta and desde > hasta:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail="La fecha «desde» no puede ser posterior a «hasta».")


@router.get("/panel", dependencies=[Depends(exigir("panel"))])
def panel(
    meses: int = Query(6, ge=1, le=24),
    desde: date | None = Query(None, description="Primer día del rango (inclusive)"),
    hasta: date | None = Query(None, description="Último día del rango (inclusive)"),
    conexion: Connection = Depends(obtener_conexion),
):
    """Indicadores del panel de monitoreo (RF06): informes, casos, excepciones y resultado del cruce, más las alertas."""
    _rango(desde, hasta)
    return indicadores(conexion, meses, desde=desde, hasta=hasta)


@router.get("/informes/{id_archivo}/respuesta-tgr.xlsx", dependencies=[Depends(exigir("descargar"))])
def respuesta_a_la_tgr(id_archivo: int, conexion: Connection = Depends(obtener_conexion)):
    """Excel con el resumen y el detalle de a quiénes se descontó y a quiénes no, y por qué."""
    return _descarga(informe_tgr.generar, conexion, id_archivo, reporte="respuesta-tgr")


@router.get("/informes/{id_archivo}/avisos-clientes.xlsx", dependencies=[Depends(exigir("descargar"))])
def avisos_a_clientes(id_archivo: int, conexion: Connection = Depends(obtener_conexion)):
    """Lista de clientes con descuento y el texto del aviso de cada uno. No se envían correos."""
    return _descarga(avisos.generar, conexion, id_archivo, reporte="avisos-clientes")


@router.get("/informes/{id_archivo}/{documento}.{formato}", dependencies=[Depends(exigir("descargar"))])
def descargar_en_otro_formato(id_archivo: int, documento: str, formato: str, conexion: Connection = Depends(obtener_conexion)):
    """Los mismos reportes en CSV (tabla plana para otros sistemas) o PDF (para leer o imprimir). El Excel va aparte."""
    if documento not in GENERADORES or formato not in TIPOS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ese reporte o formato no existe.")
    return _descarga(lambda c, i: GENERADORES[documento](c, i, formato), conexion, id_archivo, TIPOS[formato],
                     reporte=documento)


# --- Reportes parametrizables (CU09) ---
def filtros_de_la_solicitud(
    desde: date | None = Query(None, description="Primer día del rango (inclusive)"),
    hasta: date | None = Query(None, description="Último día del rango (inclusive)"),
    tesoreria: str | None = Query(None, max_length=100, description="Tesorería que emitió la resolución"),
    resultado: str | None = Query(None, max_length=30, description="Resultado del cruce"),
    tipo_cuenta: str | None = Query(None, max_length=30, description="Tipo de cuenta de la que se descontó"),
    estado: str | None = Query(None, max_length=40),
    texto: str | None = Query(None, max_length=100, description="Busca en nombre, RUT, rol o detalle"),
) -> datasets.Filtros:
    _rango(desde, hasta)
    limpio = lambda v: (v or "").strip() or None  # noqa: E731
    return datasets.Filtros(desde, hasta, limpio(tesoreria), limpio(resultado), limpio(tipo_cuenta), limpio(estado),
                            limpio(texto))


def _dataset(id_dataset: str, usuario: Usuario) -> datasets.Dataset:
    dataset = datasets.DATASETS.get(id_dataset)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ese reporte no existe.")
    if not usuario.puede(dataset.permiso):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail=f"Su rol ({usuario.rol}) no tiene permiso para este reporte.")
    return dataset


@router.get("/datasets")
def catalogo(usuario: Usuario = Depends(exigir("descargar"))):
    """Los reportes que el usuario puede generar, con los filtros que admite cada uno."""
    return [{"id": d.id, "titulo": d.titulo, "descripcion": d.descripcion, "filtros": list(d.filtros),
             "opciones": d.opciones} for d in datasets.DATASETS.values() if usuario.puede(d.permiso)]


@router.get("/datasets/{id_dataset}")
def vista_previa(id_dataset: str, filtros: datasets.Filtros = Depends(filtros_de_la_solicitud),
                 usuario: Usuario = Depends(exigir("descargar")), conexion: Connection = Depends(obtener_conexion)):
    """Las primeras filas del reporte y cuántas cumplen los filtros (CU09 paso 4)."""
    dataset = _dataset(id_dataset, usuario)
    tabla = dataset.consultar(conexion, filtros, datasets.FILAS_VISTA_PREVIA)
    return {"id": dataset.id, "titulo": dataset.titulo, "columnas": tabla.columnas, "filas": tabla.filas,
            "total": tabla.total, "filtros": filtros.descripcion(dataset.filtros)}


@router.get("/datasets/{id_dataset}/exportar.{formato}")
def exportar(id_dataset: str, formato: str, filtros: datasets.Filtros = Depends(filtros_de_la_solicitud),
             usuario: Usuario = Depends(exigir("descargar")), conexion: Connection = Depends(obtener_conexion)):
    """Descarga el reporte completo (hasta 50.000 filas) en Excel, CSV o PDF y lo registra en la bitácora (CU09)."""
    if formato not in tabulares.TIPOS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ese formato no existe.")
    dataset = _dataset(id_dataset, usuario)
    tabla = dataset.consultar(conexion, filtros, datasets.MAXIMO_FILAS)
    if tabla.total > len(tabla.filas):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=f"El reporte tiene {tabla.total:,} filas y el máximo por exportación es "
                                   f"{datasets.MAXIMO_FILAS:,}: acote el rango de fechas.".replace(",", "."))
    descripcion = filtros.descripcion(dataset.filtros)
    try:
        contenido = tabulares.renderizar(tabla, formato, dataset.titulo, descripcion)
    except tabulares.ExportacionInvalida as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    nombre = f"{dataset.id}_{date.today():%Y%m%d}.{formato}"
    _registrar_descarga(conexion, {"reporte": dataset.id, "formato": formato, "filas": len(tabla.filas),
                                   "filtros": descripcion, "archivo": nombre})
    return Response(contenido, media_type=tabulares.TIPOS[formato],
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(nombre)}"})
