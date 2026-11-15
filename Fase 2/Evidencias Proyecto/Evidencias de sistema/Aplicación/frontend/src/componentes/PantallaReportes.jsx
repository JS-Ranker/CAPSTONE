import { useState } from 'react'
import { descargarDataset, parametrosDeReporte } from '../api'
import { formatearFecha, formatearNumero } from '../formato'
import { usePeticion } from '../usePeticion'
import { Spinner } from './Spinner'

const ETIQUETAS = {
  desde: 'Desde', hasta: 'Hasta', tesoreria: 'Tesorería', resultado: 'Resultado', tipo_cuenta: 'Tipo de cuenta',
  estado: 'Estado', texto: 'Buscar',
}
const AYUDAS = {
  tesoreria: 'Ej.: Talca', texto: 'Nombre, RUT, rol o detalle',
}
const VACIOS = { desde: '', hasta: '', tesoreria: '', resultado: '', tipo_cuenta: '', estado: '', texto: '' }
const FORMATOS = { xlsx: 'Excel', pdf: 'PDF', csv: 'CSV' }

// Celda de la vista previa: las fechas con hora se acortan; el resto se muestra tal cual.
function celda(valor) {
  if (valor === null || valor === undefined || valor === '') return '—'
  if (typeof valor === 'string' && /^\d{4}-\d{2}-\d{2}T/.test(valor)) return formatearFecha(valor)
  if (typeof valor === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(valor)) return valor.split('-').reverse().join('-')
  if (typeof valor === 'number') return formatearNumero(valor)
  return String(valor)
}

function Filtro({ nombre, valor, opciones, onCambio }) {
  const id = `rep-${nombre}`
  return (
    <div className="campo">
      <label htmlFor={id}>{ETIQUETAS[nombre]}</label>
      {opciones ? (
        <select id={id} value={valor} onChange={(e) => onCambio(nombre, e.target.value)}>
          <option value="">Todos</option>
          {opciones.map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      ) : (
        <input
          id={id} type={nombre === 'desde' || nombre === 'hasta' ? 'date' : 'text'} value={valor}
          placeholder={AYUDAS[nombre]} onChange={(e) => onCambio(nombre, e.target.value)}
        />
      )}
    </div>
  )
}

// Vista previa del reporte (CU09 paso 4) y su descarga completa (paso 6).
function VistaPrevia({ consulta }) {
  const { datos: previa, error, cargando } = usePeticion(`/api/reportes/datasets/${consulta.id}?${consulta.parametros}`)
  const [formato, setFormato] = useState('xlsx')
  const [estado, setEstado] = useState({ tipo: '', mensaje: '', ocupado: false })

  async function descargar() {
    if (estado.ocupado) return
    setEstado({ tipo: 'revisando', mensaje: 'Preparando el archivo…', ocupado: true })
    try {
      await descargarDataset(consulta.id, formato, Object.fromEntries(new URLSearchParams(consulta.parametros)))
      setEstado({ tipo: 'exito', mensaje: `Reporte descargado en ${FORMATOS[formato]}. La exportación quedó registrada en la bitácora.`, ocupado: false })
    } catch (falla) {
      setEstado({ tipo: 'error', mensaje: falla.message, ocupado: false })
    }
  }

  return (
    <section className="tarjeta tarjeta--tabla" aria-labelledby="titulo-vista-previa">
      <div className="tarjeta__cabecera">
        <div>
          <h2 id="titulo-vista-previa">Vista previa</h2>
          {previa && (
            <p className="nota">
              {previa.titulo} · {formatearNumero(previa.total)} fila(s) · filtros: {previa.filtros}
              {previa.total > previa.filas.length && ` · se muestran las primeras ${previa.filas.length}`}
            </p>
          )}
        </div>
        {previa && previa.total > 0 && (
          <div className="acciones">
            <div className="campo campo--en-linea">
              <label htmlFor="rep-formato">Formato</label>
              <select id="rep-formato" value={formato} onChange={(e) => setFormato(e.target.value)}>
                {Object.entries(FORMATOS).map(([clave, nombre]) => <option key={clave} value={clave}>{nombre}</option>)}
              </select>
            </div>
            <button type="button" className="boton boton--primario" onClick={descargar} aria-disabled={estado.ocupado || undefined}>
              Descargar reporte completo
            </button>
          </div>
        )}
      </div>
      {cargando && !previa && <p className="nota"><Spinner /> Generando la vista previa…</p>}
      <p className={`aviso aviso--${estado.tipo}`} role="status" aria-live="polite">
        {estado.ocupado && <Spinner />}{estado.mensaje}
      </p>
      {error && <p className="aviso aviso--error">{error.message}</p>}
      {previa?.total === 0 && <p className="vacio">No hay datos para los filtros elegidos.</p>}
      {previa?.total > 0 && (
        <div className="tabla-contenedor">
          <table className="tabla" aria-labelledby="titulo-vista-previa">
            <thead>
              <tr>{previa.columnas.map((c) => <th key={c} scope="col">{c}</th>)}</tr>
            </thead>
            <tbody>
              {previa.filas.map((fila, i) => (
                <tr key={i}>{fila.map((v, j) => <td key={j} className={typeof v === 'number' ? 'numero' : undefined}>{celda(v)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

// Reportes parametrizables (CU09): se elige el reporte y sus filtros, se ve una vista previa y se descarga.
export function PantallaReportes() {
  const { datos: catalogo, error: errorCatalogo } = usePeticion('/api/reportes/datasets')
  const [id, setId] = useState('')
  const [filtros, setFiltros] = useState(VACIOS)
  const [consulta, setConsulta] = useState(null) // { id, parametros } de la última vista previa pedida
  const [aviso, setAviso] = useState('')

  const dataset = catalogo?.find((d) => d.id === (id || catalogo[0]?.id))

  function elegir(nuevo) {
    setId(nuevo)
    setFiltros(VACIOS)
    setConsulta(null)
    setAviso('')
  }

  function generar(evento) {
    evento.preventDefault()
    if (filtros.desde && filtros.hasta && filtros.desde > filtros.hasta) {
      setAviso('La fecha «desde» no puede ser posterior a «hasta».')
      return
    }
    setAviso('')
    setConsulta({ id: dataset.id, parametros: parametrosDeReporte(filtros) })
  }

  return (
    <>
      <section className="tarjeta" aria-labelledby="titulo-reportes">
        <div>
          <h2 id="titulo-reportes">Generar un reporte</h2>
          <p className="nota">Elija el reporte, acote lo que necesita y revise la vista previa antes de descargarlo.</p>
        </div>
        {errorCatalogo && <p className="aviso aviso--error">{errorCatalogo.message}</p>}
        {dataset && (
          <form className="formulario-reportes" onSubmit={generar}>
            <div className="campo">
              <label htmlFor="rep-dataset">Reporte</label>
              <select id="rep-dataset" value={dataset.id} onChange={(e) => elegir(e.target.value)}>
                {catalogo.map((d) => <option key={d.id} value={d.id}>{d.titulo}</option>)}
              </select>
            </div>
            <p className="nota formulario-reportes__descripcion">{dataset.descripcion}</p>
            {dataset.filtros.map((f) => (
              <Filtro
                key={f} nombre={f} valor={filtros[f]} opciones={dataset.opciones[f]}
                onCambio={(nombre, valor) => setFiltros((previo) => ({ ...previo, [nombre]: valor }))}
              />
            ))}
            <button type="submit" className="boton boton--primario formulario-reportes__boton">Ver vista previa</button>
          </form>
        )}
        <p className={`aviso ${aviso ? 'aviso--error' : ''}`} role="alert">{aviso}</p>
      </section>

      {consulta && <VistaPrevia key={`${consulta.id}?${consulta.parametros}`} consulta={consulta} />}
    </>
  )
}
