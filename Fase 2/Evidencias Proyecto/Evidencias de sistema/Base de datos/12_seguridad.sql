/* =============================================================
   TTDH Automation - 12. Inicio de sesión, sesiones y bloqueo por intentos fallidos (RF09, CU01)
   - dbo.Usuarios: se agregan la clave (hash scrypt, nunca en claro), el último acceso y el control de intentos.
   - dbo.Sesiones: una fila por inicio de sesión. Se guarda el hash SHA-256 del token, no el token. Una sesión
     se puede revocar al instante (cierre de sesión, usuario desactivado) y queda como historial de accesos.
   Se puede ejecutar más de una vez y no borra datos. Los usuarios se crean con scripts/crear_usuarios.py.
   Ejecutar después de 03_datos_iniciales.sql: sqlcmd -S localhost -E -C -f 65001 -i 12_seguridad.sql
   ============================================================= */

USE TTDH_Automation;
GO

IF COL_LENGTH(N'dbo.Usuarios', N'clave_hash') IS NULL
    ALTER TABLE dbo.Usuarios ADD clave_hash NVARCHAR(255) NULL;          -- nulo = sin clave: no puede iniciar sesión
GO
IF COL_LENGTH(N'dbo.Usuarios', N'ultimo_acceso') IS NULL
    ALTER TABLE dbo.Usuarios ADD ultimo_acceso DATETIME2(0) NULL;
GO
IF COL_LENGTH(N'dbo.Usuarios', N'intentos_fallidos') IS NULL
    ALTER TABLE dbo.Usuarios ADD intentos_fallidos INT NOT NULL CONSTRAINT DF_Usuarios_intentos DEFAULT (0);
GO
IF COL_LENGTH(N'dbo.Usuarios', N'bloqueado_hasta') IS NULL
    ALTER TABLE dbo.Usuarios ADD bloqueado_hasta DATETIME2(0) NULL;
GO

IF OBJECT_ID(N'dbo.Sesiones', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Sesiones (
        id_sesion   INT IDENTITY(1,1) CONSTRAINT PK_Sesiones PRIMARY KEY,
        id_usuario  INT NOT NULL CONSTRAINT FK_Sesiones_Usuarios REFERENCES dbo.Usuarios (id_usuario),
        token_hash  CHAR(64) NOT NULL CONSTRAINT UQ_Sesiones_token UNIQUE,   -- SHA-256 en hexadecimal
        creada      DATETIME2(0) NOT NULL CONSTRAINT DF_Sesiones_creada DEFAULT (SYSDATETIME()),
        expira      DATETIME2(0) NOT NULL,
        revocada    DATETIME2(0) NULL
    );
    CREATE INDEX IX_Sesiones_usuario ON dbo.Sesiones (id_usuario, creada);
END
GO
