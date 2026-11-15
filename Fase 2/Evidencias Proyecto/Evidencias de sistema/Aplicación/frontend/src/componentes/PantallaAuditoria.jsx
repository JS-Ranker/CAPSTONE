import { useState } from 'react'
import { formatearFecha, formatearNumero } from '../formato'
import { usePeticion } from '../usePeticion'
import { Paginacion } from './Paginacion'

const POR_PAGINA = 25

// El detalle viene como JSON; se muestra como «clave: valor» para poder leerlo.
function Detalle({ texto }) {
  if (!texto) return '—'
  try {
    const datos = JSON.parse(texto)
    return Object.entries(datos)
      .filter(([, valor]) => valor !== null && valor !== '' && !(Array.isArray(valor) && valor.length === 0))
      .map(([clave, valor]) => `${clave.replace(/_/g, ' ')}: ${typeof valor === 'object' ? JSON.stringify(valor) : valor}`)
      .join(' · ')
  } catch {
    return texto
  }
}

// Bitácora de trazabilidad (RF10): quién hizo qué y cuándo. Es de solo lectura: la tabla no admite cambios.
export function PantallaAuditoria() {
  const [filtros, setFiltros] = useState({ usuario: '', accion: '', desde: '', hasta: '' })
  const [aplicados, setAplicados] = useState(filtros)
  const [pagina, setPagina] = useState(0)
  const parametros = new URLSearchParams({ limite: POR_PAGINA, desplazamiento: pagina * POR_PAGINA })
  Object.entries(aplicados).forEach(([clave, valor]) => { if (valor.trim()) parametros.set(clave, valor.trim()) })
  const { datos, error, cargando } = usePeticion(`/api/auditoria?${parametros}`)
  const poner = (campo) => (e) => setFiltros((previo) => ({ ...previo, [campo]: e.target.value }))

  function buscar(evento) {
    evento.preventDefault()
    setPagina(0)
    setAplicados(filtros)
  }

  return (
    <section className="tarjeta tarjeta--tabla" aria-labelledby="titulo-auditoria">
      <div className="tarjeta__cabecera">
        <div>
          <h2 id="titulo-auditoria">Bitácora de trazabilidad</h2>
          <p className="nota">Cada acción de la plataforma queda registrada con su usuario y su fecha. No se puede modificar ni borrar.</p>
        </div>
        <form className="filtros" onSubmit={buscar}>
          <div className="campo">
            <label htmlFor="aud-usuario">Usuario</label>
            <input id="aud-usuario" value={filtros.usuario} onChange={poner('usuario')} placeholder="Ej.: analista" />
          </div>
          <div className="campo">
            <label htmlFor="aud-accion">Acción contiene</label>
            <input id="aud-accion" value={filtros.accion} onChange={poner('accion')} placeholder="Ej.: sesión" />
          </div>
          <div className="campo">
            <label htmlFor="aud-desde">Desde</label>
            <input id="aud-desde" type="date" value={filtros.desde} onChange={poner('desde')} />
          </div>
          <div className="campo">
            <label htmlFor="aud-hasta">Hasta</label>
            <input id="aud-hasta" type="date" value={filtros.hasta} onChange={poner('hasta')} />
          </div>
          <button type="submit" className="boton">Filtrar</button>
        </form>
      </div>
      {error && <p className="aviso aviso--error" role="alert">{error.message}</p>}
      {datos?.filas.length === 0 && <p className="vacio">No hay registros con esos filtros.</p>}
      {datos?.filas.length > 0 && (
        <div className="tabla-contenedor" aria-busy={cargando}>
          <table className="tabla" aria-labelledby="titulo-auditoria">
            <thead>
              <tr>
                <th scope="col">Fecha</th>
                <th scope="col">Usuario</th>
                <th scope="col">Acción</th>
                <th scope="col">Detalle</th>
              </tr>
            </thead>
            <tbody>
              {datos.filas.map((f) => (
                <tr key={f.id_bitacora}>
                  <td className="sin-salto">{formatearFecha(f.fecha)}</td>
                  <td><strong>{f.nombre}</strong><br /><span className="id">{f.usuario}</span></td>
                  <td>{f.accion}</td>
                  <td className="detalle-bitacora"><Detalle texto={f.detalle} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {datos && <p className="nota">{formatearNumero(datos.total)} registros</p>}
      {datos && <Paginacion pagina={pagina} total={datos.total} porPagina={POR_PAGINA} onCambiar={setPagina} etiqueta="Páginas de la bitácora" />}
    </section>
  )
}
