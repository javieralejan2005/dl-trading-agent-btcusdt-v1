import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import App from '../App.vue'
import type { Decision, Estado } from '@/api/cliente'

const CLAVE = 'clave-correcta'

const decision: Decision = {
  open_time: 1,
  fecha_vela: '2025-01-21',
  creado: '2025-01-22T00:05:00+00:00',
  estrategia: 'agente_llm',
  cierre: 106143.82,
  pronostico: -0.003,
  umbral: 0,
  senal_modelo: 'efectivo',
  distancia_sma20: 0.07,
  volatilidad_20: 0.025,
  propuesta: 'comprar',
  justificacion: '<script>alert(1)</script>',
  llm_valido: true,
  llm_latencia_ms: 3000,
  llm_modelo: 'qwen2.5:3b',
  decision_final: 'mantener',
  motivo: 'El LLM propuso comprar pero la señal del modelo no es de compra (ŷ ≤ δ).',
  rechazada: true,
  reglas: '',
  modelo_version: 'provisional-x',
  provisional: true,
}

const estado: Estado = {
  modo: 'PAPER',
  modo_datos: 'replay',
  simbolo: 'BTCUSDT',
  estado: 'activo',
  motivo_estado: '',
  ultima_vela: '2025-01-21',
  proxima_ejecucion: null,
  replay_reloj: '2025-01-22T00:05+00:00',
  cartera: { efectivo_usdt: 50000, btc: 0, precio_ref: 1, patrimonio_usdt: 50000, capital_inicial: 50000, rendimiento_pct: 0 },
  riesgo: {
    max_exposicion_pct: 100,
    perdida_diaria_max_pct: 5,
    antiguedad_max_dato_horas: 36,
    costo_por_operacion: 0,
    stop_policy: 'hold',
    fallos_consecutivos: 0,
  },
  modelo: { nombre: 'x', version: 'provisional-x', delta: 0, provisional: true },
  llm_modelo: 'qwen2.5:3b',
  ultima_decision: decision,
}

let llamadas: { url: string; metodo: string; cuerpo?: string; clave: string }[] = []

function respuesta(cuerpo: unknown, status = 200): Response {
  return new Response(JSON.stringify(cuerpo), { status, headers: { 'Content-Type': 'application/json' } })
}

beforeEach(() => {
  llamadas = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init: RequestInit) => {
      const clave = (init.headers as Record<string, string>)['X-API-Key'] ?? ''
      llamadas.push({ url, metodo: init.method ?? 'GET', cuerpo: init.body as string | undefined, clave })
      if (clave !== CLAVE) return respuesta({ detail: 'Clave incorrecta. Verifica la clave e inténtalo de nuevo.' }, 403)
      if (url.startsWith('/api/estado')) return respuesta(estado)
      if (url.startsWith('/api/decisiones')) return respuesta([decision])
      if (url.startsWith('/api/control')) return respuesta({ estado: 'detenido', mensaje: 'Agente detenido.' })
      return respuesta([])
    }),
  )
})
afterEach(() => vi.unstubAllGlobals())

async function montarYEntrar(clave = CLAVE) {
  const w = mount(App, { global: { plugins: [createPinia()] }, attachTo: document.body })
  await w.get('[data-test="clave"]').setValue(clave)
  await w.get('form').trigger('submit')
  await flushPromises()
  return w
}

describe('App', () => {
  it('muestra siempre la etiqueta PAPER', () => {
    const w = mount(App, { global: { plugins: [createPinia()] } })
    expect(w.get('[data-test="modo"]').text()).toBe('PAPER')
  })

  it('clave incorrecta: mensaje claro y la clave no se guarda en el navegador', async () => {
    const w = await montarYEntrar('mala')
    expect(w.get('[data-test="error-acceso"]').text()).toContain('Clave incorrecta')
    expect(w.find('[data-test="tabla-decisiones"]').exists()).toBe(false)
    expect(localStorage.length + sessionStorage.length).toBe(0)
    expect(document.cookie).toBe('')
    w.unmount()
  })

  it('clave correcta: panel con etiquetas REPLAY y PROVISIONAL, decisión y motivo', async () => {
    const w = await montarYEntrar()
    expect(w.get('[data-test="modo-datos"]').text()).toBe('REPLAY')
    expect(w.get('[data-test="aviso-replay"]').text()).toContain('REPLAY')
    expect(w.get('[data-test="provisional"]').text()).toContain('PROVISIONAL')
    expect(w.get('[data-test="decision"]').text()).toBe('mantener')
    expect(w.get('[data-test="ultima-vela"]').text()).toBe('2025-01-21')
    expect(w.text()).toContain('señal del modelo no es de compra')
    // el texto del LLM se muestra como texto, nunca como HTML
    expect(w.html()).not.toContain('<script>alert(1)</script>')
    expect(localStorage.length + sessionStorage.length).toBe(0)
    w.unmount()
  })

  it('Detener pide confirmación antes de llamar al backend', async () => {
    const w = await montarYEntrar()
    await w.get('[data-test="detener"]').trigger('click')
    expect(w.find('[data-test="confirmacion"]').exists()).toBe(true)
    expect(llamadas.some((l) => l.url.startsWith('/api/control'))).toBe(false)
    await w.get('[data-test="confirmar"]').trigger('click')
    await flushPromises()
    const c = llamadas.find((l) => l.url.startsWith('/api/control'))
    expect(c?.metodo).toBe('POST')
    expect(JSON.parse(c!.cuerpo!)).toEqual({ accion: 'detener', confirmar: true })
    expect(w.get('[data-test="mensaje"]').text()).toContain('detenido')
    w.unmount()
  })

  it('backend caído: mensaje útil', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('Failed to fetch'))))
    const w = await montarYEntrar()
    expect(w.get('[data-test="error-acceso"]').text()).toContain('No hay conexión con el backend')
    w.unmount()
  })
})
