import { useEffect, useState } from 'react'
import { descargarAvisosClientes, descargarRespuestaTgr, parametrosDeReporte } from '../api'
import { formatearFecha, formatearMonto, formatearNumero } from '../formato'
import { useSesion } from '../sesion'
import { usePeticion } from '../usePeticion'
import { NombreArchivo } from './NombreArchivo'
import { Spinner } from './Spinner'

const REFRESCO_MS = 30_000
const TONO_ESTADO = {
  Procesado: 'exito', Normalizado: 'exito', Recibido: 'info', 'Pendiente de Extracción': 'advertencia',
  'Error de Extracción': 'error', Error: 'error',
}
// Cada resultado del cruce lleva su nombre y su cantidad escritos: el color solo ayuda a distinguirlos.
const RESULTADOS = [
  { clave: 'descontados', nombre: 'Descontados', color: 'var(--exito)' },
  { clave: 'parciales', nombre: 'Parciales', color: 'var(--info)' },
  { clave: 'no_descontados', nombre: 'No descontados', color: 'var(--advertencia)' },
  { clave: 'en_revision', nombre: 'En revisión', color: 'var(--error)' },
]

const porcentaje = (parte, total) => (total > 0 ? Math.round((parte / total) * 100) : 0)

// dd-mm-aa del día de recepción, como la fecha de un timbre.
function fechaDeSello(texto) {
  const fecha = new Date(texto)
  if (Number.isNaN(fecha.getTime())) return ''
  const dos = (n) => String(n).padStart(2, '0')
  return `${dos(fecha.getDate())}-${dos(fecha.getMonth() + 1)}-${String(fecha.getFullYear()).slice(2)}`
}

// El informe que llegó último, con su sello y las descargas que le corresponden. Las descargas existen solo si ya se cruzó.
function UltimoInforme({ informe }) {
  const { puede } = useSesion()
  const [estado, setEstado] = useState({ tipo: '', mensaje: '', ocupado: false })
  if (!informe) {
    return (
      <section className="tarjeta" aria-labelledby="titulo-ultimo">
        <h2 id="titulo-ultimo">Último informe recibido</h2>
        <p className="vacio">Aún no se recibe ningún informe. Cárguelo en Ingesta.</p>
      </section>
    )
  }
  const cruzado = informe.con_descuento !== null && informe.con_descuento !== undefined

  async function descargar(descarga, mensaje) {
    if (estado.ocupado) return
    setEstado({ tipo: 'revisando', mensaje: 'Preparando el archivo…', ocupado: true })
    try {
      await descarga(informe.id_archivo)
      setEstado({ tipo: 'exito', mensaje, ocupado: false })
    } catch (falla) {
      setEstado({ tipo: 'error', mensaje: falla.message, ocupado: false })
    }
  }

  return (
    <section className="tarjeta ultimo-informe" aria-labelledby="titulo-ultimo">
      <div>
        <h2 id="titulo-ultimo">
          <a href={`#/cruce?informe=${informe.id_archivo}`}>#{informe.id_archivo} · <NombreArchivo nombre={informe.nombre_archivo} /></a>
        </h2>
        <dl className="ultimo-informe__datos">
          <div><dt className="oculto">Recibido</dt><dd>Recibido {formatearFecha(informe.fecha_recepcion)} por {informe.canal_origen}</dd></div>
          <div><dt className="oculto">Deudores</dt><dd><span className="cifra">{formatearNumero(informe.total_registros)}</span> deudores</dd></div>
          {cruzado && (
            <>
              <div><dt className="oculto">Con descuento</dt><dd><span className="cifra">{formatearNumero(informe.con_descuento)}</span> con descuento</dd></div>
              <div><dt className="oculto">A descontar</dt><dd><span className="cifra">{formatearMonto(informe.monto_descontado)}</span> a descontar</dd></div>
            </>
          )}
        </dl>
      </div>
      <span className={`etiqueta etiqueta--${TONO_ESTADO[informe.estado_archivo] ?? 'info'}`}>
        {informe.estado_archivo}
        <span className="etiqueta__fecha">· {fechaDeSello(informe.fecha_recepcion)}</span>
      </span>
      {cruzado && puede('descargar') && (
        <div className="acciones">
          <button type="button" className="boton boton--primario" aria-disabled={estado.ocupado || undefined}
            onClick={() => descargar(descargarRespuestaTgr, 'Informe a la TGR descargado.')}>
            {estado.ocupado ? <><Spinner /> Preparando…</> : 'Descargar informe a la TGR'}
          </button>
          <button type="button" className="boton" aria-disabled={estado.ocupado || undefined}
            onClick={() => descargar(descargarAvisosClientes, 'Lista de avisos a clientes descargada. El sistema no envía correos.')}>
            Descargar avisos a clientes
          </button>
        </div>
      )}
      <p className={`aviso aviso--${estado.tipo}`} role="status" aria-live="polite">{estado.mensaje}</p>
    </section>
  )
}

function Indicadores({ datos }) {
  const pendientes = Object.values(datos.excepciones_pendientes).reduce((a, b) => a + b, 0)
  return (
    <dl className="indicadores indicadores--anchos">
      <div><dt>Informes recibidos</dt><dd>{formatearNumero(datos.informes.total)}</dd></div>
      <div><dt>Casos cargados</dt><dd>{formatearNumero(datos.casos.total)}</dd></div>
      <div><dt>Casos por revisar</dt><dd>{formatearNumero(datos.casos.en_revision)}</dd></div>
      <div><dt>Filas rechazadas</dt><dd>{formatearNumero(datos.casos.rechazados_etl)}</dd></div>
      <div>
        <dt>Excepciones pendientes</dt>
        <dd><a href="#/excepciones">{formatearNumero(pendientes)}</a></dd>
      </div>
      <div><dt>Monto solicitado</dt><dd>{formatearMonto(datos.cruce.monto_solicitado)}</dd></div>
      <div><dt>Monto a descontar</dt><dd>{formatearMonto(datos.cruce.monto_descontado)}</dd></div>
    </dl>
  )
}

function ResultadoDelCruce({ cruce }) {
  const total = cruce.casos
  return (
    <section className="tarjeta" aria-labelledby="titulo-resultado-cruce">
      <h2 id="titulo-resultado-cruce">Resultado del cruce con el banco</h2>
      {total === 0
        ? <p className="vacio">Aún no se cruza ningún informe.</p>
        : (
          <>
            <div className="barra-apilada" role="img"
              aria-label={RESULTADOS.map((r) => `${r.nombre}: ${cruce[r.clave]}`).join(', ')}>
              {RESULTADOS.map((r) => cruce[r.clave] > 0 && (
                <span key={r.clave} style={{ width: `${porcentaje(cruce[r.clave], total)}%`, background: r.color }} />
              ))}
            </div>
            <ul className="leyenda">
              {RESULTADOS.map((r) => (
                <li key={r.clave}>
                  <span className="leyenda__marca" style={{ background: r.color }} aria-hidden="true" />
                  {r.nombre}: <strong>{formatearNumero(cruce[r.clave])}</strong> ({porcentaje(cruce[r.clave], total)} %)
                </li>
              ))}
            </ul>
            <p className="nota">
              {formatearNumero(cruce.clientes)} de {formatearNumero(total)} casos son clientes de Banco Genérico ·
              {' '}{formatearNumero(cruce.informes)} informes cruzados.
            </p>
          </>
        )}
    </section>
  )
}

function EstadoDeLosInformes({ informes }) {
  const estados = Object.entries(informes.por_estado)
  return (
    <section className="tarjeta" aria-labelledby="titulo-estados">
      <h2 id="titulo-estados">Informes por estado</h2>
      {estados.length === 0 && <p className="vacio">Aún no se recibe ningún informe.</p>}
      <ul className="leyenda leyenda--columna">
        {estados.map(([estado, cantidad]) => (
          <li key={estado}>
            <span className={`etiqueta etiqueta--${TONO_ESTADO[estado] ?? 'info'}`}>{estado}</span>
            <strong>{formatearNumero(cantidad)}</strong>
          </li>
        ))}
      </ul>
    </section>
  )
}

function PorMes({ meses }) {
  const mayor = Math.max(1, ...meses.map((m) => Number(m.solicitado)))
  return (
    <section className="tarjeta" aria-labelledby="titulo-meses">
      <h2 id="titulo-meses">Montos por mes de recepción</h2>
      {meses.length === 0 && <p className="vacio">Aún no hay informes cruzados.</p>}
      {meses.length > 0 && (
        <div className="tabla-contenedor">
          <table className="tabla" aria-labelledby="titulo-meses">
            <thead>
              <tr>
                <th scope="col">Mes</th>
                <th scope="col" className="numero">Informes</th>
                <th scope="col" className="numero">Casos</th>
                <th scope="col" className="numero">Solicitado</th>
                <th scope="col" className="numero">A descontar</th>
                <th scope="col">Descontado sobre lo solicitado</th>
              </tr>
            </thead>
            <tbody>
              {meses.map((m) => (
                <tr key={m.periodo}>
                  <td className="sin-salto">{m.periodo}</td>
                  <td className="numero">{formatearNumero(m.informes)}</td>
                  <td className="numero">{formatearNumero(m.casos)}</td>
                  <td className="numero">{formatearMonto(m.solicitado)}</td>
                  <td className="numero">{formatearMonto(m.descontado)}</td>
                  <td>
                    <div className="barra" aria-hidden="true">
                      <span className="barra__solicitado" style={{ width: `${porcentaje(Number(m.solicitado), mayor)}%` }}>
                        <span className="barra__descontado"
                          style={{ width: `${porcentaje(Number(m.descontado), Number(m.solicitado))}%` }} />
                      </span>
                    </div>
                    <span className="nota">{porcentaje(Number(m.descontado), Number(m.solicitado))} %</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

function UltimosInformes({ informes }) {
  return (
    <section className="tarjeta" aria-labelledby="titulo-recientes">
      <h2 id="titulo-recientes">Últimos informes recibidos</h2>
      {informes.length === 0 && <p className="vacio">Aún no se recibe ningún informe.</p>}
      {informes.length > 0 && (
        <div className="tabla-contenedor">
          <table className="tabla" aria-labelledby="titulo-recientes">
            <thead>
              <tr>
                <th scope="col">Informe</th>
                <th scope="col">Estado</th>
                <th scope="col">Recibido</th>
                <th scope="col">Canal</th>
                <th scope="col" className="numero">Deudores</th>
                <th scope="col" className="numero">Con descuento</th>
                <th scope="col" className="numero">A descontar</th>
              </tr>
            </thead>
            <tbody>
              {informes.map((i) => (
                <tr key={i.id_archivo}>
                  <td className="nombre"><a href={`#/cruce?informe=${i.id_archivo}`}>#{i.id_archivo} · <NombreArchivo nombre={i.nombre_archivo} /></a></td>
                  <td><span className={`etiqueta etiqueta--${TONO_ESTADO[i.estado_archivo] ?? 'info'}`}>{i.estado_archivo}</span></td>
                  <td className="sin-salto">{formatearFecha(i.fecha_recepcion)}</td>
                  <td>{i.canal_origen}</td>
                  <td className="numero">{formatearNumero(i.total_registros)}</td>
                  <td className="numero">{formatearNumero(i.con_descuento)}</td>
                  <td className="numero">{formatearMonto(i.monto_descontado)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

const NIVEL_ALERTA = { alto: 'error', medio: 'advertencia' }

// Lo que hoy necesita atención (CU06 paso 4): cada alerta lleva a la pantalla donde se resuelve.
function Alertas({ alertas }) {
  const { puede } = useSesion()
  if (alertas.length === 0) return null
  return (
    <section className="tarjeta alertas" aria-labelledby="titulo-alertas">
      <h2 id="titulo-alertas">Requiere atención</h2>
      <ul className="alertas__lista">
        {alertas.map((a) => (
          <li key={a.tipo}>
            <span className={`etiqueta etiqueta--${NIVEL_ALERTA[a.nivel] ?? 'info'}`}>{a.nivel === 'alto' ? 'Urgente' : 'Pendiente'}</span>
            <span>{a.mensaje}</span>
            {puede('leer') && <a href={a.enlace}>Ir a resolverlo</a>}
          </li>
        ))}
      </ul>
    </section>
  )
}

// Rango de fechas de los indicadores (CU06 paso 5). Vacío = todo el historial.
function RangoDeFechas({ rango, onCambio }) {
  const hoy = new Date().toLocaleDateString('sv-SE')
  return (
    <div className="filtros rango-fechas">
      <div className="campo">
        <label htmlFor="panel-desde">Desde</label>
        <input id="panel-desde" type="date" value={rango.desde} max={rango.hasta || hoy} onChange={(e) => onCambio({ ...rango, desde: e.target.value })} />
      </div>
      <div className="campo">
        <label htmlFor="panel-hasta">Hasta</label>
        <input id="panel-hasta" type="date" value={rango.hasta} min={rango.desde || undefined} onChange={(e) => onCambio({ ...rango, hasta: e.target.value })} />
      </div>
      {(rango.desde || rango.hasta) && (
        <button type="button" className="boton boton--compacto" onClick={() => onCambio({ desde: '', hasta: '' })}>Ver todo</button>
      )}
    </div>
  )
}

// Panel de monitoreo (RF06): se actualiza solo cada 30 segundos y con el botón.
export function PantallaPanel() {
  const [rango, setRango] = useState({ desde: '', hasta: '' })
  const { datos, error, cargando, actualizadoEn, recargar } = usePeticion(`/api/reportes/panel?${parametrosDeReporte(rango)}`)

  useEffect(() => {
    const temporizador = setInterval(recargar, REFRESCO_MS)
    return () => clearInterval(temporizador)
  }, [recargar])

  return (
    <>
      {datos && <Alertas alertas={datos.alertas} />}
      {datos && <UltimoInforme informe={datos.ultimos_informes[0]} />}
      {datos && <UltimosInformes informes={datos.ultimos_informes} />}
      <section className="tarjeta" aria-labelledby="titulo-panel">
        <div className="tarjeta__cabecera">
          <div>
            <h2 id="titulo-panel">Estado del proceso</h2>
            <p className="nota" role="status" aria-live="polite">
              {actualizadoEn ? `Actualizado a las ${actualizadoEn.toLocaleTimeString('es-CL')}` : 'Cargando…'}
              {' '}· se actualiza cada 30 segundos
            </p>
          </div>
          <button type="button" className="boton" onClick={recargar} aria-disabled={cargando || undefined}>
            Actualizar
          </button>
        </div>
        <RangoDeFechas rango={rango} onCambio={setRango} />
        {error && <p className="aviso aviso--error">{error.message}</p>}
        {datos && datos.informes.total === 0 && (rango.desde || rango.hasta) && (
          <p className="vacio">No hay información en el rango elegido.</p>
        )}
        {datos && <Indicadores datos={datos} />}
      </section>
      {datos && (
        <>
          <div className="rejilla-panel">
            <ResultadoDelCruce cruce={datos.cruce} />
            <EstadoDeLosInformes informes={datos.informes} />
          </div>
          <PorMes meses={datos.por_mes} />
        </>
      )}
    </>
  )
}
