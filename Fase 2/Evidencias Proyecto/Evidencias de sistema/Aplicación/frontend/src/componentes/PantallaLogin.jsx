import { useState } from 'react'
import { iniciarSesion } from '../api'
import { guardarSesion, useSesion } from '../sesion'
import { Spinner } from './Spinner'

// Inicio de sesión (CU01). Con 5 intentos fallidos seguidos el servidor bloquea la cuenta 15 minutos.
export function PantallaLogin() {
  const { motivo } = useSesion()
  const [usuario, setUsuario] = useState('')
  const [clave, setClave] = useState('')
  const [error, setError] = useState('')
  const [ocupado, setOcupado] = useState(false)

  async function entrar(evento) {
    evento.preventDefault()
    if (ocupado) return
    if (!usuario.trim() || !clave) {
      setError('Ingrese su usuario y su clave.')
      return
    }
    setOcupado(true)
    setError('')
    try {
      const respuesta = await iniciarSesion(usuario.trim(), clave)
      guardarSesion(respuesta.token, respuesta.usuario)
    } catch (falla) {
      setError(falla.message)
      setClave('')
      setOcupado(false)
    }
  }

  return (
    <main className="login">
      <form className="login__tarjeta" onSubmit={entrar} noValidate>
        <div className="marca marca--login">
          <span className="marca__simbolo" aria-hidden="true">TT</span>
          <div>
            <p className="marca__nombre">TTDH Automation</p>
            <p className="marca__organizacion">Banco Genérico</p>
          </div>
        </div>
        <h1>Iniciar sesión</h1>
        {motivo && <p className="aviso aviso--revisando" role="status">{motivo}</p>}
        <div className="campo">
          <label htmlFor="login-usuario">Usuario</label>
          <input
            id="login-usuario" autoComplete="username" autoFocus value={usuario}
            onChange={(e) => setUsuario(e.target.value)} aria-invalid={error ? true : undefined}
          />
        </div>
        <div className="campo">
          <label htmlFor="login-clave">Clave</label>
          <input
            id="login-clave" type="password" autoComplete="current-password" value={clave}
            onChange={(e) => setClave(e.target.value)} aria-invalid={error ? true : undefined}
          />
        </div>
        <p className={`aviso ${error ? 'aviso--error' : ''}`} role="alert">{error}</p>
        <button type="submit" className="boton boton--primario" aria-disabled={ocupado || undefined}>
          {ocupado ? <><Spinner /> Ingresando…</> : 'Ingresar'}
        </button>
      </form>
    </main>
  )
}
