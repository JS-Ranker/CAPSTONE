import { useEffect, useRef, useState } from 'react'
import { cambiarMiClave } from '../api'
import { Spinner } from './Spinner'

// Cambio de la propia clave, en un diálogo nativo (atrapa el foco y se cierra con Escape).
export function DialogoClave({ abierto, onCerrar }) {
  const dialogo = useRef(null)
  const [actual, setActual] = useState('')
  const [nueva, setNueva] = useState('')
  const [repetida, setRepetida] = useState('')
  const [estado, setEstado] = useState({ tipo: '', mensaje: '' })
  const [ocupado, setOcupado] = useState(false)

  useEffect(() => {
    const elemento = dialogo.current
    if (abierto && !elemento.open) elemento.showModal()
    if (!abierto && elemento.open) elemento.close()
  }, [abierto])

  function cerrar() {
    setActual(''); setNueva(''); setRepetida(''); setEstado({ tipo: '', mensaje: '' })
    onCerrar()
  }

  async function guardar(evento) {
    evento.preventDefault()
    if (ocupado) return
    if (nueva !== repetida) {
      setEstado({ tipo: 'error', mensaje: 'La clave nueva y su repetición no coinciden.' })
      return
    }
    setOcupado(true)
    try {
      await cambiarMiClave(actual, nueva)
      setActual(''); setNueva(''); setRepetida('')
      setEstado({ tipo: 'exito', mensaje: 'Clave cambiada. Sus otras sesiones se cerraron.' })
    } catch (falla) {
      setEstado({ tipo: 'error', mensaje: falla.message })
    } finally {
      setOcupado(false)
    }
  }

  return (
    <dialog ref={dialogo} className="dialogo" aria-labelledby="titulo-clave" onClose={cerrar}>
      <div className="dialogo__cabecera">
        <h2 id="titulo-clave">Cambiar mi clave</h2>
        <button type="button" className="boton boton--compacto" onClick={() => dialogo.current.close()}>Cerrar</button>
      </div>
      <form className="dialogo__formulario" onSubmit={guardar} noValidate>
        <div className="campo">
          <label htmlFor="clave-actual">Clave actual</label>
          <input id="clave-actual" type="password" autoComplete="current-password" value={actual} onChange={(e) => setActual(e.target.value)} />
        </div>
        <div className="campo">
          <label htmlFor="clave-nueva">Clave nueva</label>
          <input id="clave-nueva" type="password" autoComplete="new-password" value={nueva} onChange={(e) => setNueva(e.target.value)} />
        </div>
        <div className="campo">
          <label htmlFor="clave-repetida">Repita la clave nueva</label>
          <input id="clave-repetida" type="password" autoComplete="new-password" value={repetida} onChange={(e) => setRepetida(e.target.value)} />
        </div>
        <p className="nota">Mínimo 8 caracteres, combinando letras con números o símbolos.</p>
        <p className={`aviso aviso--${estado.tipo}`} role="status" aria-live="polite">{estado.mensaje}</p>
        <button type="submit" className="boton boton--primario" aria-disabled={ocupado || undefined}>
          {ocupado ? <><Spinner /> Guardando…</> : 'Guardar clave'}
        </button>
      </form>
    </dialog>
  )
}
