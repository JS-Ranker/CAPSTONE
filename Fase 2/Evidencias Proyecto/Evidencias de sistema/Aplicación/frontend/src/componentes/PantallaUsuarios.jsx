import { useState } from 'react'
import { crearUsuario, modificarUsuario, restablecerClave } from '../api'
import { formatearFecha } from '../formato'
import { useSesion } from '../sesion'
import { usePeticion } from '../usePeticion'
import { Spinner } from './Spinner'

const VACIO = { usuario: '', nombre: '', rol: '', clave: '' }

function NuevoUsuario({ roles, onCreado }) {
  const [datos, setDatos] = useState(VACIO)
  const [estado, setEstado] = useState({ tipo: '', mensaje: '' })
  const [ocupado, setOcupado] = useState(false)
  const poner = (campo) => (e) => setDatos((previo) => ({ ...previo, [campo]: e.target.value }))

  async function crear(evento) {
    evento.preventDefault()
    if (ocupado) return
    if (!datos.usuario.trim() || !datos.nombre.trim() || !datos.rol || !datos.clave) {
      setEstado({ tipo: 'error', mensaje: 'Complete todos los campos.' })
      return
    }
    setOcupado(true)
    try {
      await crearUsuario({ ...datos, usuario: datos.usuario.trim() })
      setEstado({ tipo: 'exito', mensaje: `Usuario «${datos.usuario.trim()}» creado. Entréguele su clave por un medio seguro.` })
      setDatos(VACIO)
      onCreado()
    } catch (falla) {
      setEstado({ tipo: 'error', mensaje: falla.message })
    } finally {
      setOcupado(false)
    }
  }

  return (
    <section className="tarjeta" aria-labelledby="titulo-nuevo-usuario">
      <h2 id="titulo-nuevo-usuario">Nuevo usuario</h2>
      <form className="formulario formulario--usuario" onSubmit={crear} noValidate>
        <div className="campo">
          <label htmlFor="nu-usuario">Usuario</label>
          <input id="nu-usuario" autoComplete="off" value={datos.usuario} onChange={poner('usuario')} />
        </div>
        <div className="campo">
          <label htmlFor="nu-nombre">Nombre completo</label>
          <input id="nu-nombre" autoComplete="off" value={datos.nombre} onChange={poner('nombre')} />
        </div>
        <div className="campo">
          <label htmlFor="nu-rol">Rol</label>
          <select id="nu-rol" value={datos.rol} onChange={poner('rol')}>
            <option value="">Elegir…</option>
            {roles?.map((r) => <option key={r.id_rol} value={r.nombre}>{r.nombre}</option>)}
          </select>
        </div>
        <div className="campo">
          <label htmlFor="nu-clave">Clave inicial</label>
          <input id="nu-clave" type="password" autoComplete="new-password" value={datos.clave} onChange={poner('clave')} />
        </div>
        <button type="submit" className="boton boton--primario" aria-disabled={ocupado || undefined}>
          {ocupado ? <><Spinner /> Creando…</> : 'Crear usuario'}
        </button>
      </form>
      <p className="nota">La clave debe tener al menos 8 caracteres y combinar letras con números o símbolos.</p>
      <p className={`aviso aviso--${estado.tipo}`} role="status" aria-live="polite">{estado.mensaje}</p>
    </section>
  )
}

function FilaUsuario({ fila, roles, esYo, onCambio, onError }) {
  const [claveNueva, setClaveNueva] = useState(null) // null: cerrado; texto: campo abierto
  const [ocupado, setOcupado] = useState(false)

  async function aplicar(accion) {
    if (ocupado) return
    setOcupado(true)
    try {
      await accion()
      onError('')
      onCambio()
    } catch (falla) {
      onError(falla.message)
    } finally {
      setOcupado(false)
    }
  }

  async function guardarClave(evento) {
    evento.preventDefault()
    await aplicar(async () => {
      await restablecerClave(fila.id_usuario, claveNueva)
      setClaveNueva(null)
    })
  }

  return (
    <>
      <tr className={fila.activo ? undefined : 'fila--inactiva'}>
        <td className="nombre">
          <strong>{fila.nombre}</strong>
          <br /><span className="id">{fila.usuario}{esYo ? ' · usted' : ''}</span>
        </td>
        <td>
          <select
            aria-label={`Rol de ${fila.nombre}`} value={fila.rol} disabled={ocupado}
            onChange={(e) => aplicar(() => modificarUsuario(fila.id_usuario, { rol: e.target.value }))}
          >
            {roles?.map((r) => <option key={r.id_rol} value={r.nombre}>{r.nombre}</option>)}
          </select>
        </td>
        <td>
          <span className={`etiqueta etiqueta--${fila.activo ? 'exito' : 'error'}`}>{fila.activo ? 'Activo' : 'Inactivo'}</span>
          {fila.bloqueado ? <span className="etiqueta etiqueta--advertencia">Bloqueado</span> : null}
        </td>
        <td className="sin-salto">{fila.ultimo_acceso ? formatearFecha(fila.ultimo_acceso) : 'Nunca'}</td>
        <td>
          <div className="acciones-fila">
            <button type="button" className="boton boton--compacto" disabled={ocupado} onClick={() => setClaveNueva(claveNueva === null ? '' : null)}>
              Restablecer clave
            </button>
            <button
              type="button" className="boton boton--compacto" disabled={ocupado || esYo}
              title={esYo ? 'No puede desactivar su propia cuenta' : undefined}
              onClick={() => aplicar(() => modificarUsuario(fila.id_usuario, { activo: !fila.activo }))}
            >
              {fila.activo ? 'Desactivar' : 'Activar'}
            </button>
          </div>
        </td>
      </tr>
      {claveNueva !== null && (
        <tr className="fila--detalle">
          <td colSpan={5}>
            <form className="filtros" onSubmit={guardarClave}>
              <div className="campo">
                <label htmlFor={`clave-${fila.id_usuario}`}>Clave nueva para {fila.nombre}</label>
                <div className="filtros__busqueda">
                  <input
                    id={`clave-${fila.id_usuario}`} type="password" autoComplete="new-password" autoFocus
                    value={claveNueva} onChange={(e) => setClaveNueva(e.target.value)}
                  />
                  <button type="submit" className="boton boton--primario" disabled={ocupado || !claveNueva}>Guardar</button>
                  <button type="button" className="boton" onClick={() => setClaveNueva(null)}>Cancelar</button>
                </div>
              </div>
              <p className="nota">Se cierran sus sesiones abiertas y se levanta el bloqueo, si lo tenía.</p>
            </form>
          </td>
        </tr>
      )}
    </>
  )
}

// Usuarios y roles (RF09). Solo el Administrador entra aquí; el servidor lo exige además de ocultarse el menú.
export function PantallaUsuarios() {
  const { usuario } = useSesion()
  const [version, setVersion] = useState(0)
  const [error, setError] = useState('')
  const { datos, error: errorLista } = usePeticion('/api/usuarios', version)
  const { datos: roles } = usePeticion('/api/roles')
  const actualizar = () => setVersion((n) => n + 1)

  return (
    <>
      <NuevoUsuario roles={roles} onCreado={actualizar} />
      <section className="tarjeta tarjeta--tabla" aria-labelledby="titulo-usuarios">
        <h2 id="titulo-usuarios">Usuarios de la plataforma</h2>
        {(error || errorLista) && <p className="aviso aviso--error" role="alert">{error || errorLista.message}</p>}
        {datos && (
          <div className="tabla-contenedor">
            <table className="tabla" aria-labelledby="titulo-usuarios">
              <thead>
                <tr>
                  <th scope="col">Usuario</th>
                  <th scope="col">Rol</th>
                  <th scope="col">Estado</th>
                  <th scope="col">Último acceso</th>
                  <th scope="col"><span className="visualmente-oculto">Acciones</span></th>
                </tr>
              </thead>
              <tbody>
                {datos.map((fila) => (
                  <FilaUsuario
                    key={fila.id_usuario} fila={fila} roles={roles} esYo={fila.usuario === usuario?.usuario}
                    onCambio={actualizar} onError={setError}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
        {roles && (
          <dl className="lista-datos">
            {roles.map((r) => <div key={r.id_rol}><dt>{r.nombre}</dt><dd>{r.descripcion}</dd></div>)}
          </dl>
        )}
      </section>
    </>
  )
}
