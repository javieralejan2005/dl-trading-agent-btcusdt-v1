/**
 * Cliente HTTP del gateway. Tipos generados del OpenAPI del backend (`make openapi` → schema.d.ts).
 * La clave API se recibe como argumento: vive SOLO en memoria (Pinia); nunca en localStorage, cookies ni VITE_*.
 * El navegador solo habla con /api y /ws del backend: jamás con MEXC ni con el broker.
 */
import type { components } from './schema'

type S = components['schemas']
export type Estado = S['Estado']
export type RespuestaVelas = S['RespuestaVelas']
export type DecisionResumen = S['DecisionResumen']
export type DecisionDetalle = S['DecisionDetalle']
export type OperacionCerrada = S['OperacionCerrada']
export type Metricas = S['Metricas']
export type ErrorRegistrado = S['ErrorRegistrado']
export type RegistroBitacora = S['RegistroBitacora']
export type VerificacionBitacora = S['VerificacionBitacora']
export type RespuestaSimple = S['RespuestaSimple']
export type Control = S['Control']

export class ErrorApi extends Error {
  constructor(
    public estado: number,
    mensaje: string,
    public codigo = 'error',
  ) {
    super(mensaje)
  }
}

const MENSAJES: Record<number, string> = {
  401: 'Falta la clave de acceso. Inicia sesión de nuevo.',
  403: 'Clave incorrecta. Verifica la clave del servidor.',
  503: 'El servidor no está listo (¿falta AGENT_API_KEY?).',
}

/** Petición con reintentos limitados y espera creciente (0.5, 1, 2 s) ante fallos de red o 5xx. */
export async function pedir<T>(
  clave: string,
  ruta: string,
  opciones: { metodo?: 'GET' | 'POST'; cuerpo?: unknown; reintentos?: number } = {},
): Promise<T> {
  const reintentos = opciones.reintentos ?? (opciones.metodo === 'POST' ? 0 : 2)
  for (let intento = 0; ; intento++) {
    let r: Response
    try {
      r = await fetch(`/api${ruta}`, {
        method: opciones.metodo ?? 'GET',
        headers: {
          'X-API-Key': clave,
          ...(opciones.cuerpo !== undefined ? { 'Content-Type': 'application/json' } : {}),
        },
        body: opciones.cuerpo !== undefined ? JSON.stringify(opciones.cuerpo) : undefined,
      })
    } catch {
      if (intento < reintentos) {
        await new Promise((ok) => setTimeout(ok, 500 * 2 ** intento))
        continue
      }
      throw new ErrorApi(0, 'No hay conexión con el backend. ¿Está corriendo `make up`?', 'sin_conexion')
    }
    if (r.status >= 500 && intento < reintentos) {
      await new Promise((ok) => setTimeout(ok, 500 * 2 ** intento))
      continue
    }
    if (!r.ok) {
      let mensaje = ''
      let codigo = 'error'
      try {
        const j = (await r.json()) as { error?: { mensaje?: string; codigo?: string } }
        mensaje = j.error?.mensaje ?? ''
        codigo = j.error?.codigo ?? codigo
      } catch {
        mensaje = r.statusText
      }
      throw new ErrorApi(r.status, mensaje || MENSAJES[r.status] || `Error HTTP ${r.status}`, codigo)
    }
    return (await r.json()) as T
  }
}
