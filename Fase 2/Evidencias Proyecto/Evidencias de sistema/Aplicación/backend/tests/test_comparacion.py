"""Comparación histórica entre dos cruces (RF10): lógica pura y endpoint contra SQL Server."""
from copy import deepcopy
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.modulos.cruce import comparacion, servicio
from app.modulos.cruce.reglas import DESCONTADO, NO_DESCONTADO
from app.modulos.recepcion import api as recepcion_api
from app.modulos.recepcion import procesar_pendientes
from tests.test_cruce import UTM, periodo
from tests.test_recepcion import recibir


def deuda(id_caso, rut, demanda, resultado=NO_DESCONTADO, monto=100_000, descontado=0, **extra):
    return {"id_caso": id_caso, "rut": rut, "dv": "1", "nombre": f"Cliente {rut}", "rol": f"R-{demanda}",
            "id_demanda": demanda, "fecha_oficio": "2026-10-01", "resultado": resultado, "saldo_total": Decimal(0),
            "monto_solicitado": Decimal(monto), "monto_descontado": Decimal(descontado),
            "monto_pendiente": Decimal(monto - descontado), "motivo": "", **extra}


def cruce(id_archivo, resultados, **extra):
    base = {"id_archivo": id_archivo, "id_ejecucion": id_archivo, "periodo": "2026-10", "fecha": "2026-10-05",
            "valor_utm": Decimal(70_000), "nombre_archivo": f"informe_{id_archivo}.csv", "casos": len(resultados),
            "clientes": 0, "descontados": 0, "parciales": 0, "no_descontados": len(resultados), "en_revision": 0,
            "monto_solicitado": Decimal(sum(r["monto_solicitado"] for r in resultados)),
            "monto_descontado": Decimal(sum(r["monto_descontado"] for r in resultados))}
    return base | {"resultados": resultados} | extra


def test_detecta_nuevos_los_que_salieron_y_los_que_cambiaron():
    antes = cruce(1, [deuda(1, "111", "D1"), deuda(2, "222", "D2"), deuda(3, "333", "D3"), deuda(4, "444", "D4")])
    despues = cruce(2, [
        deuda(11, "111", "D1"),                                                              # igual
        deuda(12, "222", "D2", resultado=DESCONTADO, descontado=100_000),                    # cambió el resultado
        deuda(13, "333", "D3", monto=150_000),                                               # cambió la deuda
        deuda(15, "555", "D5"),                                                              # nueva
    ])                                                                                       # 444 ya no viene
    r = comparacion.comparar(antes, despues)

    assert r["resumen"] == {"nuevos": 1, "salieron": 1, "cambiaron": 2, "cambiaron_resultado": 1, "sin_cambios": 1}
    assert [(f["tipo"], f["rut"]) for f in r["filas"]] == [
        ("Cambió", "222"), ("Cambió", "333"), ("Nuevo", "555"), ("Ya no viene", "444")]
    cambio = r["filas"][0]["cambios"]
    assert {c["campo"] for c in cambio} == {"resultado", "monto_descontado"}
    assert next(c for c in cambio if c["campo"] == "resultado")["antes"] == NO_DESCONTADO
    assert r["filas"][1]["cambios"][0]["despues"] == Decimal(150_000)
    casos = next(i for i in r["indicadores"] if i["metrica"] == "casos")
    assert (casos["base"], casos["actual"], casos["diferencia"]) == (4, 4, 0)
    monto = next(i for i in r["indicadores"] if i["metrica"] == "monto_descontado")
    assert monto["diferencia"] == Decimal(100_000)


def test_informes_iguales_no_tienen_diferencias():
    resultados = [deuda(1, "111", "D1"), deuda(2, "222", "D2")]
    r = comparacion.comparar(cruce(1, resultados), cruce(2, deepcopy(resultados)))
    assert r["filas"] == [] and r["resumen"]["sin_cambios"] == 2


def test_la_deuda_se_identifica_por_rut_y_demanda_aunque_cambie_el_orden():
    antes = cruce(1, [deuda(1, "111", "D1", monto=10), deuda(2, "111", "D2", monto=20)])
    despues = cruce(2, [deuda(8, "111", "D2", monto=20), deuda(9, "111", "D1", monto=10)])
    assert comparacion.comparar(antes, despues)["resumen"]["sin_cambios"] == 2


def test_sin_id_de_demanda_se_usa_el_rol_y_las_claves_repetidas_se_emparejan_en_orden():
    def sin_demanda(id_caso, rut, rol, monto):
        return deuda(id_caso, rut, None, monto=monto) | {"rol": rol}
    antes = cruce(1, [sin_demanda(1, "111", "R-1", 10), sin_demanda(2, "111", "R-1", 20)])
    despues = cruce(2, [sin_demanda(5, "111", "R-1", 10), sin_demanda(6, "111", "R-1", 25)])
    r = comparacion.comparar(antes, despues)
    assert r["resumen"]["sin_cambios"] == 1 and r["resumen"]["cambiaron"] == 1 and r["resumen"]["nuevos"] == 0


# ---------------------------------------------------------------- contra SQL Server
@pytest.fixture
def dos_informes(conexion_etl, almacen):
    """Los informes 02 y 05 (el segundo mes), recibidos, procesados y cruzados en ese orden."""
    ids = []
    for nombre in ("02_informe_valido.csv", "05_informe_mes2_con_repetidos.csv"):
        documento = recibir(conexion_etl, almacen, nombre).documento
        procesar_pendientes(conexion_etl, almacen)
        servicio.fijar_utm(conexion_etl, periodo(conexion_etl, documento.id_archivo), UTM)
        servicio.cruzar_informe(conexion_etl, documento.id_archivo)
        ids.append(documento.id_archivo)
    return ids


def test_comparar_informes_con_el_anterior_por_defecto(conexion_etl, dos_informes):
    primero, segundo = dos_informes
    r = comparacion.comparar_informes(conexion_etl, segundo)
    assert r["base"]["id_archivo"] == primero and r["actual"]["id_archivo"] == segundo
    resumen, casos = r["resumen"], {i["metrica"]: i for i in r["indicadores"]}
    assert resumen["nuevos"] + resumen["cambiaron"] + resumen["sin_cambios"] == casos["casos"]["actual"]
    assert resumen["salieron"] + resumen["cambiaron"] + resumen["sin_cambios"] == casos["casos"]["base"]
    assert comparacion.comparar_informes(conexion_etl, segundo, primero)["base"]["id_archivo"] == primero


def test_el_primer_informe_no_tiene_anterior_ni_se_compara_consigo_mismo(conexion_etl, dos_informes):
    primero, _ = dos_informes
    with pytest.raises(servicio.CruceNoPosible, match="anterior"):
        comparacion.comparar_informes(conexion_etl, primero)
    with pytest.raises(servicio.CruceNoPosible, match="distinto"):
        comparacion.comparar_informes(conexion_etl, primero, primero)


def test_api_de_comparacion(conexion_etl, dos_informes):
    primero, segundo = dos_informes
    app.dependency_overrides[recepcion_api.obtener_conexion] = lambda: conexion_etl
    try:
        cliente = TestClient(app)
        ok = cliente.get("/api/cruce/comparacion", params={"actual": segundo})
        assert ok.status_code == 200 and ok.json()["base"]["id_archivo"] == primero
        assert cliente.get("/api/cruce/comparacion", params={"actual": primero}).status_code == 409
        assert cliente.get("/api/cruce/comparacion", params={"actual": segundo, "base": segundo}).status_code == 409
        assert cliente.get("/api/cruce/comparacion", params={"actual": 999999}).status_code == 404
        assert cliente.get("/api/cruce/comparacion", params={"actual": segundo, "base": 999999}).status_code == 404
        assert cliente.get("/api/cruce/comparacion").status_code == 422
    finally:
        app.dependency_overrides.clear()
