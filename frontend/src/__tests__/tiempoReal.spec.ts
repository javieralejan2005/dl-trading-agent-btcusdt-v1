import { afterEach, describe, expect, it, vi } from 'vitest'
import { TiempoReal, type EstadoConexion } from '@/api/tiempoReal'

class SocketFalso {
  static todos: SocketFalso[] = []
  onopen: (() => void) | null = null
  onmessage: ((m: MessageEvent) => void) | null = null
  onclose: (() => void) | null = null
  onerror: (() => void) | null = null
  enviados: string[] = []
  constructor(public url: string) {
    SocketFalso.todos.push(this)
  }
  send(s: string) {
    this.enviados.push(s)
  }
  close() {
    this.onclose?.()
  }
  abrir() {
    this.onopen?.()
    this.onmessage?.({ data: JSON.stringify({ tipo: 'hola', datos: {} }) } as MessageEvent)
  }
}

afterEach(() => {
  vi.useRealTimers()
  SocketFalso.todos = []
})

describe('TiempoReal', () => {
  it('autentica, cae, usa sondeo de respaldo y reconecta con espera creciente', async () => {
    vi.useFakeTimers()
    const estados: EstadoConexion[] = []
    const sondear = vi.fn<() => Promise<void>>(async () => {})
    const t = new TiempoReal({
      url: 'ws://x/ws', clave: 'k', sondear, sondeoMs: 1000,
      alEvento: () => {}, alEstado: (e) => estados.push(e),
      crearSocket: (u) => new SocketFalso(u) as unknown as WebSocket,
    })
    t.iniciar()
    SocketFalso.todos[0]!.abrir()
    expect(JSON.parse(SocketFalso.todos[0]!.enviados[0]!)).toEqual({ tipo: 'auth', clave: 'k' })
    expect(estados[estados.length - 1]).toBe('ws')
    // caída del WebSocket → sondeo inmediato y reconexión a 1 s
    SocketFalso.todos[0]!.close()
    expect(estados[estados.length - 1]).toBe('sondeo')
    expect(sondear).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1000)
    expect(SocketFalso.todos).toHaveLength(2)
    expect(sondear.mock.calls.length).toBeGreaterThanOrEqual(2) // sondeo periódico mientras no hay WS
    SocketFalso.todos[1]!.close() // segunda caída → espera 2 s
    await vi.advanceTimersByTimeAsync(1500)
    expect(SocketFalso.todos).toHaveLength(2)
    await vi.advanceTimersByTimeAsync(600)
    expect(SocketFalso.todos).toHaveLength(3)
    SocketFalso.todos[2]!.abrir() // reconectado: se detiene el sondeo
    const n = sondear.mock.calls.length
    await vi.advanceTimersByTimeAsync(5000)
    expect(sondear.mock.calls.length).toBe(n)
    expect(estados[estados.length - 1]).toBe('ws')
    t.detener()
  })

  it('la espera de reconexión crece y se acota a 30 s', () => {
    const t = new TiempoReal({ url: '', clave: '', sondear: async () => {}, alEvento: () => {}, alEstado: () => {} })
    const esperas = []
    for (let i = 0; i < 8; i++) {
      esperas.push(t.esperaSiguiente())
      ;(t as unknown as { intento: number }).intento++
    }
    expect(esperas).toEqual([1000, 2000, 4000, 8000, 16000, 30000, 30000, 30000])
  })
})
