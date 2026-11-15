import { useEffect, useState } from 'react'
import { abrirDocumento, cargarImagen } from '../api'
import { Icono } from './Icono'
import { Spinner } from './Spinner'

// Abre (o descarga) un documento original. Va con la sesión, por eso no es un enlace directo.
export function BotonDocumento({ url, children }) {
  const [ocupado, setOcupado] = useState(false)
  const [error, setError] = useState('')

  async function abrir() {
    if (ocupado) return
    setOcupado(true)
    setError('')
    try {
      await abrirDocumento(url)
    } catch (falla) {
      setError(falla.message)
    } finally {
      setOcupado(false)
    }
  }

  return (
    <>
      <button type="button" className="boton" onClick={abrir} aria-disabled={ocupado || undefined}>
        {ocupado ? <Spinner /> : <Icono nombre="archivo" tamano={18} />} {children}
      </button>
      {error && <span className="nota nota__error" role="alert">{error}</span>}
    </>
  )
}

// Foto del informe: se pide con la sesión y se muestra desde una dirección temporal.
export function ImagenProtegida({ url, alt }) {
  const [estado, setEstado] = useState({ url: null, error: '' })

  useEffect(() => {
    let direccion = null
    let vigente = true
    cargarImagen(url)
      .then((nueva) => {
        if (vigente) setEstado({ url: (direccion = nueva), error: '' })
        else URL.revokeObjectURL(nueva)
      })
      .catch((falla) => { if (vigente) setEstado({ url: null, error: falla.message }) })
    return () => {
      vigente = false
      if (direccion) URL.revokeObjectURL(direccion)
    }
  }, [url])

  if (estado.error) return <p className="aviso aviso--error">{estado.error}</p>
  if (!estado.url) return <p className="nota"><Spinner /> Cargando la foto…</p>
  return <img src={estado.url} alt={alt} />
}
