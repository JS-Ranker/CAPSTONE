"""Reportes parametrizables (CU09, RF11): los datos procesados como tablas filtrables, con vista previa y exportación.

Cinco reportes: informes recibidos, casos TGR, resultado del cruce, excepciones y bitácora de auditoría. Cada uno
declara qué filtros admite; los demás se ignoran. El rango de fechas incluye los dos extremos.

Equivalencias con el ERS (que habla de «tipo de cuenta» y «sucursal»): el tipo de cuenta es el de las cuentas de las
que se descontó, y la «sucursal» de la TGR es la Tesorería que emitió la resolución.
"""
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Connection, text

from ...db import transaccion
from ..excepciones import servicio as excepciones

MAXIMO_FILAS = 50_000  # tope de una exportación
FILAS_VISTA_PREVIA = 20


@dataclass(frozen=True)
class Filtros:
    desde: date | None = None
    hasta: date | None = None
    tesoreria: str | None = None
    resultado: str | None = None
    tipo_cuenta: str | None = None
    estado: str | None = None
    texto: str | None = None

    def descripcion(self, admitidos: tuple[str, ...]) -> str:
        """Los filtros aplicados, en texto, para dejarlos escritos en el reporte."""
        partes = []
        for nombre in admitidos:
            valor = getattr(self, nombre)
            if valor:
                partes.append(f"{nombre.replace('_', ' ')}: {valor.strftime('%d-%m-%Y') if isinstance(valor, date) else valor}")
        return " · ".join(partes) or "sin filtros"


@dataclass(frozen=True)
class Tabla:
    columnas: list[str]
    filas: list[list]
    total: int


@dataclass(frozen=True)
class Dataset:
    id: str
    titulo: str
    descripcion: str
    filtros: tuple[str, ...]
    permiso: str
    consultar: Callable[[Connection, Filtros, int], Tabla]
    opciones: dict[str, list[str]]  # valores posibles de los filtros de lista


def _like(valor: str) -> str:
    return "%" + valor.strip().replace("[", "[[]").replace("%", "[%]").replace("_", "[_]") + "%"


class _Consulta:
    """Arma las condiciones de un reporte: solo agrega las de los filtros que vienen con valor."""

    def __init__(self, filtros: Filtros):
        self.filtros, self.condiciones, self.parametros = filtros, [], {}

    def rango(self, columna: str) -> "_Consulta":
        if self.filtros.desde:
            self.condiciones.append(f"{columna} >= CAST(:desde AS DATE)")
            self.parametros["desde"] = self.filtros.desde
        if self.filtros.hasta:
            self.condiciones.append(f"{columna} < DATEADD(DAY, 1, CAST(:hasta AS DATE))")
            self.parametros["hasta"] = self.filtros.hasta
        return self

    def igual(self, columna: str, filtro: str) -> "_Consulta":
        if valor := getattr(self.filtros, filtro):
            self.condiciones.append(f"{columna} = :{filtro}")
            self.parametros[filtro] = valor
        return self

    def contiene(self, columnas: list[str], filtro: str) -> "_Consulta":
        if valor := getattr(self.filtros, filtro):
            self.condiciones.append("(" + " OR ".join(f"{c} LIKE :{filtro}" for c in columnas) + ")")
            self.parametros[filtro] = _like(valor)
        return self

    def donde(self, extra: str = "") -> str:
        condiciones = ([extra] if extra else []) + self.condiciones
        return "WHERE " + " AND ".join(condiciones) if condiciones else ""


def _ejecutar(conexion: Connection, encabezados: list[str], seleccion: str, desde_sql: str, consulta: _Consulta,
              orden: str, limite: int, extra: str = "") -> Tabla:
    donde = consulta.donde(extra)
    with transaccion(conexion):
        total = conexion.execute(text(f"SELECT COUNT(*) FROM {desde_sql} {donde}"), consulta.parametros).scalar_one()
        filas = conexion.execute(text(
            f"SELECT {seleccion} FROM {desde_sql} {donde} ORDER BY {orden} "
            "OFFSET 0 ROWS FETCH NEXT :limite ROWS ONLY"), consulta.parametros | {"limite": limite}).all()
    return Tabla(encabezados, [list(f) for f in filas], total)


# ------------------------------------------------------------------ los reportes
def _informes(conexion: Connection, filtros: Filtros, limite: int) -> Tabla:
    consulta = _Consulta(filtros).rango("a.fecha_recepcion").igual("a.estado_archivo", "estado")
    return _ejecutar(
        conexion, ["N° informe", "Archivo", "Canal", "Remitente", "Tipo de documento", "Fecha de recepción", "Estado",
                   "Registros", "Confianza OCR (%)"],
        "a.id_archivo, a.nombre_archivo, a.canal_origen, a.remitente, a.tipo_documento, a.fecha_recepcion, "
        "a.estado_archivo, a.total_registros, a.confianza_extraccion",
        "dbo.Archivos_TGR a", consulta, "a.fecha_recepcion DESC, a.id_archivo DESC", limite)


def _casos(conexion: Connection, filtros: Filtros, limite: int) -> Tabla:
    consulta = _Consulta(filtros).rango("c.fec_ing").contiene(["c.tesoreria"], "tesoreria") \
        .contiene(["c.nom_cli", "c.rol", "c.rut_limpio"], "texto")
    return _ejecutar(
        conexion, ["N° informe", "RUT", "Nombre", "Rol / expediente", "ID demanda", "N° resolución", "Tesorería",
                   "Fecha oficio", "Fecha de ingreso", "Monto solicitado", "Revisión manual"],
        "inf.id_archivo, c.rut_limpio + N'-' + c.dv_limpio, c.nom_cli, c.rol, c.id_demanda, c.n_resol, c.tesoreria, "
        "c.fecha_oficio, c.fec_ing, c.monto_solicitado, CASE WHEN c.rev_manual_bit = 1 THEN N'Sí' ELSE N'No' END",
        "core.casos_tgr c OUTER APPLY (SELECT TOP 1 e.id_archivo FROM etl.resultados r JOIN etl.ejecuciones e "
        "ON e.id_ejecucion = r.id_ejecucion WHERE r.id_caso = c.id_caso AND r.resultado = N'Cargado') inf",
        consulta, "c.fec_ing DESC, c.id_caso DESC", limite)


def _cruce(conexion: Connection, filtros: Filtros, limite: int) -> Tabla:
    consulta = _Consulta(filtros).rango("e.fecha").igual("r.resultado", "resultado") \
        .contiene(["c.tesoreria"], "tesoreria").contiene(["c.nom_cli", "c.rut_limpio"], "texto")
    if filtros.tipo_cuenta:  # solo los casos con algún descuento de una cuenta de ese tipo
        consulta.condiciones.append(
            "EXISTS (SELECT 1 FROM cruce.descuentos d JOIN banco.cuentas b ON b.id_cuenta = d.id_cuenta "
            "WHERE d.id_resultado = r.id_resultado AND b.tipo_cuenta = :tipo_cuenta)")
        consulta.parametros["tipo_cuenta"] = filtros.tipo_cuenta
    return _ejecutar(
        conexion, ["N° informe", "Periodo", "Fecha del cruce", "RUT", "Nombre", "Rol / expediente", "Tesorería",
                   "Fecha oficio", "Deuda solicitada", "Saldo total", "Monto descontado", "Monto pendiente",
                   "Resultado", "Motivo"],
        "e.id_archivo, e.periodo, e.fecha, c.rut_limpio + N'-' + c.dv_limpio, c.nom_cli, c.rol, c.tesoreria, "
        "c.fecha_oficio, r.monto_solicitado, r.saldo_total, r.monto_descontado, r.monto_pendiente, r.resultado, r.motivo",
        "cruce.ejecuciones e JOIN cruce.resultados r ON r.id_ejecucion = e.id_ejecucion "
        "JOIN core.casos_tgr c ON c.id_caso = r.id_caso",
        consulta, "e.fecha DESC, e.id_ejecucion DESC, c.rut_limpio, r.id_resultado", limite,
        extra="e.id_ejecucion = (SELECT MAX(x.id_ejecucion) FROM cruce.ejecuciones x WHERE x.id_archivo = e.id_archivo)")


def _excepciones(conexion: Connection, filtros: Filtros, limite: int) -> Tabla:
    consulta = _Consulta(filtros).rango("fecha").igual("estado", "estado") \
        .contiene(["nom_cli", "rol", "rut", "archivo_origen"], "texto")
    donde = consulta.donde()
    with transaccion(conexion):
        total = conexion.execute(text(f"{excepciones._EXCEPCIONES} SELECT COUNT(*) FROM excepciones {donde}"),
                                 consulta.parametros).scalar_one()
        filas = conexion.execute(text(
            f"{excepciones._EXCEPCIONES} SELECT tipo, estado, id_informe, archivo_origen, "
            "CASE WHEN rut IS NULL THEN NULL ELSE rut + N'-' + dv END, nom_cli, rol, motivo, fecha, observacion "
            f"FROM excepciones {donde} ORDER BY fecha DESC, tipo, id OFFSET 0 ROWS FETCH NEXT :limite ROWS ONLY"),
            consulta.parametros | {"limite": limite}).all()
    return Tabla(["Tipo", "Estado", "N° informe", "Archivo", "RUT", "Nombre", "Rol / expediente", "Motivo", "Fecha",
                  "Observación"], [list(f) for f in filas], total)


def _bitacora(conexion: Connection, filtros: Filtros, limite: int) -> Tabla:
    consulta = _Consulta(filtros).rango("b.timestamp_accion") \
        .contiene(["b.accion_ejecutada", "b.detalle_cambio", "u.usuario_ad"], "texto")
    return _ejecutar(
        conexion, ["N°", "Fecha y hora", "Usuario", "Nombre", "Acción", "Detalle"],
        "b.id_bitacora, b.timestamp_accion, u.usuario_ad, u.nombre_completo, b.accion_ejecutada, b.detalle_cambio",
        "dbo.Bitacora_Trazabilidad b JOIN dbo.Usuarios u ON u.id_usuario = b.id_usuario", consulta,
        "b.id_bitacora DESC", limite)


RESULTADOS = ["Descontado", "Descontado parcial", "No descontado", "En revisión"]
TIPOS_CUENTA = ["Cuenta RUT", "Cuenta corriente", "Chequera electrónica", "Cuenta de ahorro"]

DATASETS: dict[str, Dataset] = {d.id: d for d in (
    Dataset("informes", "Informes recibidos", "Los documentos que llegaron de la TGR, con su canal y estado.",
            ("desde", "hasta", "estado"), "descargar", _informes,
            {"estado": ["Recibido", "Normalizado", "Pendiente de Extracción", "Error de Extracción", "Procesado", "Error"]}),
    Dataset("casos", "Casos TGR", "Los deudores cargados, uno por resolución.",
            ("desde", "hasta", "tesoreria", "texto"), "descargar", _casos, {}),
    Dataset("cruce", "Resultado del cruce", "A quién se descontó y a quién no, por deudor (cruce vigente de cada informe).",
            ("desde", "hasta", "resultado", "tipo_cuenta", "tesoreria", "texto"), "descargar", _cruce,
            {"resultado": RESULTADOS, "tipo_cuenta": TIPOS_CUENTA}),
    Dataset("excepciones", "Excepciones", "Casos por revisar, filas rechazadas e informes con error de extracción.",
            ("desde", "hasta", "estado", "texto"), "descargar", _excepciones,
            {"estado": [excepciones.PENDIENTE, excepciones.RESUELTO, excepciones.DESCARTADO]}),
    Dataset("bitacora", "Bitácora de auditoría", "Quién hizo qué y cuándo. Solo para Auditor y Administrador.",
            ("desde", "hasta", "texto"), "auditar", _bitacora, {}),
)}
