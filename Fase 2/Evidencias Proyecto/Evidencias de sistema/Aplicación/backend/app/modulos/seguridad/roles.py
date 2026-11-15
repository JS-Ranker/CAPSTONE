"""Roles, permisos y el usuario de la sesión (RF09). Sin dependencias de FastAPI ni de la base."""
from dataclasses import dataclass

ADMINISTRADOR = "Administrador"
ANALISTA = "Analista de Conciliación"
AUDITOR = "Auditor"
CONSULTA = "Consulta"

# permiso -> roles que lo tienen (los nombres de rol son los de 03_datos_iniciales.sql)
PERMISOS: dict[str, frozenset[str]] = {
    "panel": frozenset({ADMINISTRADOR, ANALISTA, AUDITOR, CONSULTA}),   # Dashboard
    "leer": frozenset({ADMINISTRADOR, ANALISTA, AUDITOR}),              # ver informes, casos, cruces, insights
    "descargar": frozenset({ADMINISTRADOR, ANALISTA, AUDITOR}),         # informe a la TGR y avisos a clientes
    "operar": frozenset({ADMINISTRADOR, ANALISTA}),                     # cargar, ETL, cruce, UTM, excepciones, IA
    "auditar": frozenset({ADMINISTRADOR, AUDITOR}),                     # bitácora de trazabilidad
    "administrar": frozenset({ADMINISTRADOR}),                          # usuarios y roles
}


@dataclass(frozen=True)
class Usuario:
    id_usuario: int | None  # nulo solo en las pruebas: la acción queda a nombre del usuario técnico
    usuario: str
    nombre: str
    rol: str

    def puede(self, permiso: str) -> bool:
        return self.rol in PERMISOS[permiso]

    @property
    def permisos(self) -> list[str]:
        return sorted(permiso for permiso, roles in PERMISOS.items() if self.rol in roles)
