"""API REST de TTDH Automation.

Ejecutar desde la carpeta backend/:  uvicorn app.main:app --reload
Documentación interactiva:            http://localhost:8000/docs
"""
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .config import settings
from .db import engine
from .modulos.cruce.api import router as cruce_router
from .modulos.etl.api import router as etl_router
from .modulos.excepciones.api import router as excepciones_router
from .modulos.ia.api import router as ia_router
from .modulos.recepcion.api import router as recepcion_router
from .modulos.reportes.api import router as reportes_router
from .modulos.seguridad.api import router as seguridad_router

app = FastAPI(title="TTDH Automation API", version="0.1.0")
app.include_router(recepcion_router)
app.include_router(etl_router)
app.include_router(excepciones_router)
app.include_router(ia_router)
app.include_router(cruce_router)
app.include_router(reportes_router)
app.include_router(seguridad_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    """Verifica que la API esté en ejecución."""
    return {"estado": "ok", "servicio": "TTDH Automation API"}


@app.get("/api/health/db")
def health_db():
    """Verifica la conexión con SQL Server y que el esquema esté creado."""
    try:
        with engine.connect() as conn:
            roles = conn.execute(text("SELECT COUNT(*) FROM dbo.Roles")).scalar_one()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail=f"Sin conexión a la base de datos: {exc.__class__.__name__}") from exc
    return {"estado": "ok", "base_datos": settings.db_name, "roles": roles}
