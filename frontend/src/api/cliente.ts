/**
 * Cliente HTTP del backend. Los tipos vienen de `schema.d.ts`, generado del OpenAPI (make openapi).
 * La clave API se recibe como argumento: vive SOLO en memoria (store de Pinia), nunca en
 * localStorage, cookies ni variables VITE_*.
 */
import type { components } from './schema'

export type Estado = components['schemas']['Estado']
export type Decision = components['schemas']['Decision']
export type ErrorRegistrado = components['schemas']['ErrorRegistrado']
export type PuntoPatrimonio = components['schemas']['PuntoPatrimonio']
export type VelaApi = components['schemas']['VelaApi']
export type Orden = components['schemas']['Orden']
export type RespuestaCiclo = components['schemas']['RespuestaCiclo']
export type RespuestaControl = components['schemas']['RespuestaControl']
export type Control = components['schemas']['Control']

export class ErrorApi extends Error {
  constructor(
    public estado: number,
    mensaje: string,
  ) {
    super(mensaje)
  }
}

const MENSAJES: Record<number, string> = {
  401: 'Falta la clave de acceso. Inicia sesión de nuevo.',
  403: 'Clave incorrecta. Verifica la clave del servidor.',
  503: 'El servidor no está listo (¿falta AGENT_API_KEY o Ollama no responde?).',
}

export async function pedir<T>(
  clave: string,
  ruta: string,
  opciones: { metodo?: 'GET' | 'POST'; cuerpo?: unknown } = {},
): Promise<T> {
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
    throw new ErrorApi(0, 'No hay conexión con el backend. ¿Está corriendo `make dev-backend`?')
  }
  if (!r.ok) {
    let detalle = ''
    try {
      const j: unknown = await r.json()
      if (j && typeof j === 'object' && 'detail' in j && typeof j.detail === 'string') detalle = j.detail
    } catch {
      detalle = r.statusText
    }
    throw new ErrorApi(r.status, detalle || MENSAJES[r.status] || `Error HTTP ${r.status}`)
  }
  return (await r.json()) as T
}
