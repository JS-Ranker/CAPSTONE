// Sesión del usuario (RF09). El token vive solo mientras la pestaña esté abierta (sessionStorage): al cerrar el
// navegador hay que volver a entrar. El servidor es quien decide los permisos; aquí solo se guardan para mostrar u
// ocultar opciones.
import { useSyncExternalStore } from 'react'

const CLAVE = 'ttdh.sesion'

function leer() {
  try {
    return JSON.parse(sessionStorage.getItem(CLAVE))
  } catch {
    return null
  }
}

function escribir(valor) {
  try {
    if (valor) sessionStorage.setItem(CLAVE, JSON.stringify(valor))
    else sessionStorage.removeItem(CLAVE)
  } catch {
    // Sin almacenamiento (modo privado estricto): la sesión dura hasta recargar la página.
  }
}

let actual = leer() // { token, usuario: { usuario, nombre, rol, permisos } } o null
let motivo = '' // por qué se cerró la sesión (p. ej. expiró), para mostrarlo en el inicio de sesión
const oyentes = new Set()
const avisar = () => oyentes.forEach((oyente) => oyente())

export const obtenerToken = () => actual?.token ?? null

export function guardarSesion(token, usuario) {
  actual = { token, usuario }
  motivo = ''
  escribir(actual)
  avisar()
}

// Actualiza quién es el usuario (su rol pudo cambiar) sin pedir el inicio de sesión de nuevo.
export function actualizarUsuario(usuario) {
  if (!actual) return
  actual = { ...actual, usuario }
  escribir(actual)
  avisar()
}

export function cerrarSesionLocal(porQue = '') {
  if (!actual && !porQue) return
  actual = null
  motivo = porQue
  escribir(null)
  avisar()
}

const suscribir = (oyente) => {
  oyentes.add(oyente)
  return () => oyentes.delete(oyente)
}

export function useSesion() {
  const sesion = useSyncExternalStore(suscribir, () => actual)
  const permisos = sesion?.usuario?.permisos ?? []
  return { usuario: sesion?.usuario ?? null, puede: (permiso) => permisos.includes(permiso), motivo }
}
