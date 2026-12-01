/**
 * Tiempo real: WebSocket backend → navegador con RECONEXIÓN automática (espera creciente 1, 2, 4… hasta 30 s)
 * y RESPALDO por sondeo (polling) mientras el WebSocket no está conectado.
 */
export type EstadoConexion = 'conectando' | 'ws' | 'reconectando' | 'sondeo' | 'detenido'

export interface OpcionesTiempoReal {
  url: string
  clave: string
  alEvento: (tipo: string, datos: unknown) => void
  alEstado: (e: EstadoConexion, detalle: string) => void
  sondear: () => Promise<void>
  sondeoMs?: number
  crearSocket?: (url: string) => WebSocket
}

export class TiempoReal {
  private ws: WebSocket | null = null
  private intento = 0
  private temporizador: ReturnType<typeof setTimeout> | null = null
  private sondeo: ReturnType<typeof setInterval> | null = null
  private activo = true

  constructor(private o: OpcionesTiempoReal) {}

  iniciar(): void {
    this.activo = true
    this.conectar()
  }

  detener(): void {
    this.activo = false
    if (this.temporizador) clearTimeout(this.temporizador)
    this.pararSondeo()
    this.ws?.close()
    this.o.alEstado('detenido', 'Conexión cerrada.')
  }

  esperaSiguiente(): number {
    return Math.min(30_000, 1000 * 2 ** this.intento)
  }

  private conectar(): void {
    this.o.alEstado(this.intento ? 'reconectando' : 'conectando', `Intento ${this.intento + 1}`)
    let ws: WebSocket
    try {
      ws = (this.o.crearSocket ?? ((u) => new WebSocket(u)))(this.o.url)
    } catch {
      this.programarReconexion()
      return
    }
    this.ws = ws
    ws.onopen = () => ws.send(JSON.stringify({ tipo: 'auth', clave: this.o.clave }))
    ws.onmessage = (m: MessageEvent) => {
      const msg = JSON.parse(String(m.data)) as { tipo: string; datos: unknown }
      if (msg.tipo === 'hola') {
        this.intento = 0
        this.pararSondeo()
        this.o.alEstado('ws', 'WebSocket conectado')
      }
      this.o.alEvento(msg.tipo, msg.datos)
    }
    ws.onclose = () => {
      this.ws = null
      if (this.activo) this.programarReconexion()
    }
    ws.onerror = () => ws.close()
  }

  private programarReconexion(): void {
    this.iniciarSondeo()
    const espera = this.esperaSiguiente()
    this.intento++
    this.o.alEstado('sondeo', `WebSocket caído: sondeo de respaldo; reconexión en ${Math.round(espera / 1000)} s`)
    this.temporizador = setTimeout(() => this.activo && this.conectar(), espera)
  }

  private iniciarSondeo(): void {
    if (this.sondeo) return
    void this.o.sondear()
    this.sondeo = setInterval(() => void this.o.sondear(), this.o.sondeoMs ?? 10_000)
  }

  private pararSondeo(): void {
    if (this.sondeo) clearInterval(this.sondeo)
    this.sondeo = null
  }
}
