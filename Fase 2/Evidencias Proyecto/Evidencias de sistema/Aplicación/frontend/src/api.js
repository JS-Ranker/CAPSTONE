// Llamadas a la API (en desarrollo, Vite redirige /api al backend: ver vite.config.js).
import { cerrarSesionLocal, obtenerToken } from './sesion'

// Cabecera de autorización de la sesión abierta (vacía si no hay sesión).
const conSesion = (cabeceras = {}) => {
  const token = obtenerToken()
  return token ? { ...cabeceras, Authorization: `Bearer ${token}` } : cabeceras
}

// Si el servidor dice que la sesión ya no vale (venció, la cerraron o desactivaron al usuario), se vuelve al inicio.
function sesionVencida(respuesta, teniaSesion) {
  if (respuesta.status === 401 && teniaSesion) cerrarSesionLocal('Su sesión terminó. Inicie sesión nuevamente.')
}

export class ErrorApi extends Error {
  constructor(mensaje, estado, detalle) {
    super(mensaje)
    this.estado = estado
    this.detalle = detalle
  }
}

// Mensaje entendible para el usuario a partir de la respuesta de FastAPI ({ detail: ... }).
function mensajeDeError(cuerpo, estado) {
  const detalle = cuerpo?.detail
  if (typeof detalle === 'string') return detalle
  if (detalle?.mensaje) return detalle.mensaje
  if (estado === 422) return 'La solicitud no es válida.'
  return 'Ocurrió un error en el servidor. Intente nuevamente.'
}

export async function pedir(url, opciones = {}) {
  let respuesta
  const teniaSesion = obtenerToken() !== null
  try {
    respuesta = await fetch(url, { ...opciones, headers: conSesion(opciones.headers) })
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new ErrorApi('No se pudo conectar con la API. ¿Está ejecutándose el backend?', 0)
  }
  const cuerpo = await respuesta.json().catch(() => null)
  if (!respuesta.ok) {
    sesionVencida(respuesta, teniaSesion)
    throw new ErrorApi(mensajeDeError(cuerpo, respuesta.status), respuesta.status, cuerpo?.detail)
  }
  return cuerpo
}

export function subirDocumento(archivo) {
  const datos = new FormData()
  datos.append('archivo', archivo)
  return pedir('/api/recepcion/archivos', { method: 'POST', body: datos })
}

export const revisarCorreo = () => pedir('/api/recepcion/revisar/correo', { method: 'POST' })
export const revisarSftp = () => pedir('/api/recepcion/revisar/sftp', { method: 'POST' })

export const listarRemitentes = () => pedir('/api/recepcion/remitentes')
export const agregarRemitente = (correo, nombre) => pedir('/api/recepcion/remitentes', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ correo, nombre }),
})
export const quitarRemitente = (id) => pedir(`/api/recepcion/remitentes/${id}`, { method: 'DELETE' })

export const procesarArchivo = (idArchivo) => pedir(`/api/etl/archivos/${idArchivo}`, { method: 'POST' })

// Bandeja de Excepciones (CU05). tipo: 'caso' | 'rechazo'.
export const revisarExcepcion = (tipo, id, { accion, observacion, datos }) => pedir(
  `/api/excepciones/${tipo}/${id}/revisiones`,
  { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ accion, observacion, datos }) },
)

// Informe con error de extracción: corregir y enviar al ETL, volver a leerlo, o descartarlo / dejarlo pendiente.
const enviarJson = (url, cuerpo) => pedir(url, {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo),
})
export const procesarDocumento = (id, cuerpo) => enviarJson(`/api/excepciones/documento/${id}/procesar`, cuerpo)
export const reextraerDocumento = (id, observacion) => enviarJson(
  `/api/excepciones/documento/${id}/reextraer`, { accion: 'reextraer', observacion })
export const revisarDocumento = (id, { accion, observacion }) => enviarJson(
  `/api/excepciones/documento/${id}/revisiones`, { accion, observacion })

// Módulo de IA (CU08): accion 'aplicar' (la validación sugerida) o 'revisar' (descartar).
export const revisarInsight = (id, { accion, observacion }) => pedir(`/api/ia/insights/${id}/revision`, {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ accion, observacion }),
})

// Cruce con Banco Genérico (RF04): UTM del mes (periodo 'aaaa-mm') y cruce de un informe.
export const fijarUtm = (periodo, valor) => pedir(`/api/cruce/utm/${periodo}`, {
  method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ valor }),
})
export const obtenerUtmOficial = (periodo) => pedir(`/api/cruce/utm/${periodo}/oficial`, { method: 'POST' })
export const cruzarInforme =(idArchivo) => pedir(`/api/cruce/informes/${idArchivo}/cruzar`, { method: 'POST' })

// Reportes del cruce de un informe (RF07, RF11): respuesta a la TGR y avisos a clientes, en Excel, PDF o CSV.
async function descargarArchivo(url, nombreFallback) {
  let respuesta
  try {
    respuesta = await fetch(url, { headers: conSesion() })
  } catch {
    throw new ErrorApi('No se pudo conectar con la API. ¿Está ejecutándose el backend?', 0)
  }
  if (!respuesta.ok) {
    sesionVencida(respuesta, true)
    const cuerpo = await respuesta.json().catch(() => null)
    throw new ErrorApi(mensajeDeError(cuerpo, respuesta.status), respuesta.status, cuerpo?.detail)
  }
  const nombre = /filename\*=UTF-8''([^;]+)/.exec(respuesta.headers.get('content-disposition') ?? '')?.[1]
  const enlace = document.createElement('a')
  enlace.href = URL.createObjectURL(await respuesta.blob())
  enlace.download = nombre ? decodeURIComponent(nombre) : nombreFallback
  enlace.click()
  URL.revokeObjectURL(enlace.href)
}

const descargarReporte = (idArchivo, ruta, nombreBase) => descargarArchivo(
  `/api/reportes/informes/${idArchivo}/${ruta}`, `${nombreBase}_${idArchivo}.${ruta.split('.').pop()}`)

export const descargarRespuestaTgr = (idArchivo, formato = 'xlsx') => descargarReporte(idArchivo, `respuesta-tgr.${formato}`, 'respuesta_tgr')
export const descargarAvisosClientes = (idArchivo, formato = 'xlsx') => descargarReporte(idArchivo, `avisos-clientes.${formato}`, 'avisos_clientes')

// Reportes parametrizables (CU09): los filtros vacíos no se envían.
export function parametrosDeReporte(filtros) {
  const parametros = new URLSearchParams()
  Object.entries(filtros).forEach(([clave, valor]) => { if (String(valor ?? '').trim()) parametros.set(clave, String(valor).trim()) })
  return parametros.toString()
}
export const descargarDataset = (id, formato, filtros) => descargarArchivo(
  `/api/reportes/datasets/${id}/exportar.${formato}?${parametrosDeReporte(filtros)}`, `${id}.${formato}`)

// Documentos originales (PDF, fotos): el enlace directo no puede llevar la sesión, así que se piden con ella y se
// abren desde la memoria del navegador. Los que el navegador no muestra (Word, Excel) se descargan.
async function pedirDocumento(url) {
  let respuesta
  try {
    respuesta = await fetch(url, { headers: conSesion() })
  } catch {
    throw new ErrorApi('No se pudo conectar con la API. ¿Está ejecutándose el backend?', 0)
  }
  if (!respuesta.ok) {
    sesionVencida(respuesta, true)
    const cuerpo = await respuesta.json().catch(() => null)
    throw new ErrorApi(mensajeDeError(cuerpo, respuesta.status), respuesta.status, cuerpo?.detail)
  }
  return respuesta
}

export async function abrirDocumento(url) {
  const ventana = window.open('', '_blank') // se abre al hacer clic: así el navegador no la bloquea
  try {
    const respuesta = await pedirDocumento(url)
    const disposicion = respuesta.headers.get('content-disposition') ?? ''
    const enlace = URL.createObjectURL(await respuesta.blob())
    if (ventana && !disposicion.startsWith('attachment')) {
      ventana.location.href = enlace
    } else {
      ventana?.close()
      const nombre = /filename\*=UTF-8''([^;]+)/.exec(disposicion)?.[1] ?? /filename="?([^";]+)"?/.exec(disposicion)?.[1]
      const descarga = document.createElement('a')
      descarga.href = enlace
      descarga.download = nombre ? decodeURIComponent(nombre) : 'documento'
      descarga.click()
    }
    setTimeout(() => URL.revokeObjectURL(enlace), 60_000)
  } catch (error) {
    ventana?.close()
    throw error
  }
}

// Foto del informe para mostrarla en la página: devuelve una dirección temporal (hay que liberarla con revokeObjectURL).
export async function cargarImagen(url) {
  return URL.createObjectURL(await (await pedirDocumento(url)).blob())
}

// Sesión y administración de usuarios (RF09).
const json = (metodo, cuerpo) => ({
  method: metodo, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo),
})
export const iniciarSesion = (usuario, clave) => pedir('/api/auth/login', json('POST', { usuario, clave }))
export const cerrarSesion = () => pedir('/api/auth/logout', { method: 'POST' })
export const miPerfil = () => pedir('/api/auth/yo')
export const cambiarMiClave = (actual, nueva) => pedir('/api/auth/clave', json('POST', { actual, nueva }))
export const crearUsuario = (datos) => pedir('/api/usuarios', json('POST', datos))
export const modificarUsuario = (id, cambios) => pedir(`/api/usuarios/${id}`, json('PATCH', cambios))
export const restablecerClave = (id, clave) => pedir(`/api/usuarios/${id}/clave`, json('POST', { clave }))
