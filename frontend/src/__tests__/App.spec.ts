import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'

vi.mock('lightweight-charts', () => {
  const serie = { setData: vi.fn<() => void>() }
  const chart = {
    addSeries: vi.fn<() => typeof serie>(() => serie),
    panes: () => [0, 1, 2].map(() => ({ setHeight: vi.fn<() => void>() })),
    timeScale: () => ({ fitContent: vi.fn<() => void>() }),
    remove: vi.fn<() => void>(),
  }
  return { createChart: vi.fn<() => typeof chart>(() => chart), CandlestickSeries: {}, LineSeries: {}, HistogramSeries: {} }
})

import App from '../App.vue'

const CLAVE = 'clave-correcta'
const estado = {
  modo: 'PAPER', modo_datos: 'replay', simbolo: 'BTCUSDT', temporalidad: '4h', estado: 'activo', kill_switch: false, pausado: false,
  ultima_vela: '2025-06-03T00:00+00:00', proxima_ejecucion: null, replay_reloj: '2025-06-03T04:05+00:00',
  fuente: { descripcion: 'fixtures locales', estado: 'replay' },
  cartera: { efectivo: 50000, patrimonio: 50000, capital_inicial: 50000, pico: 50000, racha_perdidas: 0 },
  posicion: null, pendiente: null,
  riesgo: { perdida_diaria_max_pct: 5, drawdown_max_pct: 20, racha_perdidas_max: 4, posiciones_max: 1, modo_tamano: 'kelly', riesgo_fijo_pct: 0.5, kelly_fraccion: 0.5, kelly_min_operaciones: 30 },
  costos: { escenario: 'realista', taker: 0.0005, deslizamiento: 0.0002 },
  modelo: { nombre: 'logistica', version: 'abc', usable: false, umbral: null },
  agentes: { activos: true, llm: 'qwen2.5:3b', pesos: { tecnico: 0.25 }, auditoria: {} },
  vela_en_curso: null,
}
const decisionDetalle = {
  open_time: 1, fecha: '2025-06-03T00:00+00:00', accion: 'vetada_ia', motivo: 'El decisor vetó la entrada.', bitacora_seq: 7,
  traza: {
    velas: { desde: 'a', hasta: 'b', n: 400, sha256: 'f'.repeat(64) },
    modelo: { nombre: 'logistica', usable: false, p: 0.3, umbral: null },
    voto: {
      agentes: [
        { rol: 'tecnico', voto: 'vetar', confianza: 0.9, razon: '<img src=x onerror=alert(1)>', evidencia: ['rsi14: 69'], valido: true, latencia_ms: 4000, prompt_version: '1.0.0', prompt_sha256: 'a'.repeat(64), alertas: [] },
        { rol: 'sentimiento', voto: 'abstener', confianza: 0, razon: 'fallo', evidencia: [], valido: false, latencia_ms: null, prompt_version: '1.0.0', prompt_sha256: 'b'.repeat(64), alertas: [] },
      ],
      coordinacion: { veredicto: 'vetar', puntuacion: -0.9, respaldo: false, veto_fuerte: 'tecnico', pesos: { tecnico: 0.25, sentimiento: 0.25 }, acuerdos: ['Vetan: tecnico'], conflictos: [], explicacion: 'S = −0.900; veto fuerte de tecnico' },
    },
    chequeos_riesgo: [{ nombre: 'kill_switch', ok: true, detalle: 'ok' }],
  },
}
const velas = { velas: [{ t: 1, fecha: 'x', open: 1, high: 2, low: 0.5, close: 1.5, volume: 1 }], indicadores: { sma20: [null], sma50: [null], bb_inf: [null], bb_sup: [null], vwap20: [null], rsi14: [null], macd: [null], macd_senal: [null], macd_hist: [null] }, en_curso: null, nota: '' }
const metricas = { paper: { escenario_costos: 'realista', operaciones: 0, ganadoras: 0, win_rate: null, wilson_inf: 0, wilson_sup: 1, expectativa_usdt: null, expectativa_r: null, profit_factor: null, rr_neto: null, acierto_equilibrio: null, drawdown_max: 0, sharpe: null, rendimiento_neto: 0, comisiones_totales: 0 }, backtest: null, curva: [] }

let llamadas: { url: string; metodo: string; cuerpo?: string }[] = []
const resp = (c: unknown, status = 200) => new Response(JSON.stringify(c), { status, headers: { 'Content-Type': 'application/json' } })

beforeEach(() => {
  llamadas = []
  vi.stubGlobal('WebSocket', undefined)
  vi.stubGlobal(
    'fetch',
    vi.fn<(url: string, init: RequestInit) => Promise<Response>>(async (url: string, init: RequestInit) => {
      const clave = (init.headers as Record<string, string>)['X-API-Key']
      llamadas.push({ url, metodo: init.method ?? 'GET', cuerpo: init.body as string | undefined })
      if (clave !== CLAVE) return resp({ error: { codigo: 'prohibido', mensaje: 'Clave incorrecta. Verifica la clave e inténtalo de nuevo.' } }, 403)
      if (url.startsWith('/api/estado')) return resp(estado)
      if (url.startsWith('/api/velas')) return resp(velas)
      if (url.startsWith('/api/decisiones/')) return resp(decisionDetalle)
      if (url.startsWith('/api/decisiones')) return resp([{ open_time: 1, fecha: decisionDetalle.fecha, accion: 'vetada_ia', motivo: 'vetó', bitacora_seq: 7 }])
      if (url.startsWith('/api/metricas')) return resp(metricas)
      if (url.startsWith('/api/bitacora/verificar')) return resp({ ok: true, registros: 7, primer_error: null, detalle: 'Cadena íntegra: 7 registros.', ultimo_hash: 'h' })
      if (url.startsWith('/api/control')) return resp({ ok: true, mensaje: 'Kill switch ACTIVADO', estado: 'kill_switch' })
      return resp([])
    }),
  )
})
afterEach(() => vi.unstubAllGlobals())

async function entrar(clave = CLAVE) {
  const w = mount(App, { global: { plugins: [createPinia()] }, attachTo: document.body })
  await w.get('[data-test="clave"]').setValue(clave)
  await w.get('form').trigger('submit')
  await flushPromises()
  await flushPromises()
  return w
}

describe('App', () => {
  it('muestra siempre la etiqueta PAPER', () => {
    expect(mount(App, { global: { plugins: [createPinia()] } }).get('[data-test="modo"]').text()).toBe('PAPER')
  })

  it('clave incorrecta: mensaje claro y la clave no se guarda en el navegador', async () => {
    const w = await entrar('mala')
    expect(w.get('[data-test="error-acceso"]').text()).toContain('Clave incorrecta')
    expect(localStorage.length + sessionStorage.length).toBe(0)
    expect(document.cookie).toBe('')
    w.unmount()
  })

  it('panel: REPLAY, modo regla+riesgo, gráfico, métricas y Reflejo con agentes', async () => {
    const w = await entrar()
    expect(w.get('[data-test="modo-datos"]').text()).toBe('REPLAY')
    expect(w.get('[data-test="modo-regla"]').text()).toContain('regla técnica + riesgo')
    expect(w.find('[data-test="grafico"]').exists()).toBe(true)
    expect(w.get('[data-test="metricas"]').text()).toContain('Wilson')
    expect(w.get('[data-test="reflejo-accion"]').text()).toBe('vetada_ia')
    expect(w.get('[data-test="tabla-agentes"]').text()).toContain('proxy precio/volumen')
    expect(w.html()).not.toContain('<img src=x')  // el texto del LLM se muestra como texto
    expect(w.get('[data-test="verificacion"]').text()).toContain('íntegra')
    expect(llamadas.every((l) => l.url.startsWith('/api/'))).toBe(true)  // el navegador nunca llama a MEXC ni al broker
    w.unmount()
  })

  it('kill switch pide confirmación antes de llamar al backend', async () => {
    const w = await entrar()
    await w.get('[data-test="kill"]').trigger('click')
    expect(w.find('[data-test="confirmacion"]').exists()).toBe(true)
    expect(llamadas.some((l) => l.url.startsWith('/api/control'))).toBe(false)
    await w.get('[data-test="confirmar"]').trigger('click')
    await flushPromises()
    const c = llamadas.find((l) => l.url.startsWith('/api/control'))
    expect(JSON.parse(c!.cuerpo!)).toEqual({ accion: 'kill_switch', confirmar: true })
    w.unmount()
  })

  it('backend caído: mensaje útil tras reintentos', async () => {
    vi.stubGlobal('fetch', vi.fn<() => Promise<never>>(async () => Promise.reject(new TypeError('Failed to fetch'))))
    vi.useFakeTimers()
    const w = mount(App, { global: { plugins: [createPinia()] } })
    await w.get('[data-test="clave"]').setValue(CLAVE)
    await w.get('form').trigger('submit')
    await vi.runAllTimersAsync()
    vi.useRealTimers()
    await flushPromises()
    expect(w.get('[data-test="error-acceso"]').text()).toContain('No hay conexión con el backend')
  })
})
