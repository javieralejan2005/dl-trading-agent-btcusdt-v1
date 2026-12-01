import { defineStore } from 'pinia'
import {
  ErrorApi,
  pedir,
  type Control,
  type DecisionDetalle,
  type DecisionResumen,
  type ErrorRegistrado,
  type Estado,
  type Metricas,
  type OperacionCerrada,
  type RegistroBitacora,
  type RespuestaSimple,
  type RespuestaVelas,
  type VerificacionBitacora,
} from '@/api/cliente'
import { TiempoReal, type EstadoConexion } from '@/api/tiempoReal'

let tiempoReal: TiempoReal | null = null

/**
 * Estado global de la UI. El modo es siempre PAPER: no existe modo real de órdenes.
 * La clave API solo vive en memoria: al recargar la página hay que volver a escribirla.
 */
export const useAgenteStore = defineStore('agente', {
  state: () => ({
    modo: 'PAPER' as const,
    clave: '',
    estado: null as Estado | null,
    velas: null as RespuestaVelas | null,
    decisiones: [] as DecisionResumen[],
    seleccionada: null as DecisionDetalle | null,
    operaciones: [] as OperacionCerrada[],
    metricas: null as Metricas | null,
    errores: [] as ErrorRegistrado[],
    bitacora: [] as RegistroBitacora[],
    verificacion: null as VerificacionBitacora | null,
    conexion: 'detenido' as EstadoConexion,
    conexionDetalle: '',
    mensaje: '',
    error: '',
    cargando: false,
    ocupado: false,
  }),
  getters: {
    autenticado: (s) => s.clave !== '' && s.estado !== null,
  },
  actions: {
    async entrar(clave: string) {
      this.error = ''
      this.cargando = true
      try {
        this.estado = await pedir<Estado>(clave, '/estado')
        this.clave = clave
        await this.refrescar()
        this.conectarTiempoReal()
      } catch (e) {
        this.clave = ''
        this.estado = null
        this.error = e instanceof ErrorApi ? e.message : 'Error inesperado al iniciar sesión.'
      } finally {
        this.cargando = false
      }
    },
    salir() {
      tiempoReal?.detener()
      tiempoReal = null
      this.$reset()
    },
    conectarTiempoReal() {
      if (typeof WebSocket === 'undefined') return
      const proto = location.protocol === 'https:' ? 'wss' : 'ws'
      tiempoReal = new TiempoReal({
        url: `${proto}://${location.host}/ws`,
        clave: this.clave,
        sondear: () => this.refrescar(),
        alEstado: (e, d) => {
          this.conexion = e
          this.conexionDetalle = d
        },
        alEvento: (tipo, datos) => {
          if (tipo === 'decision' || tipo === 'ciclo' || tipo === 'estado') void this.refrescar()
          if (tipo === 'vela_en_curso' && this.velas) this.velas = { ...this.velas, en_curso: datos as RespuestaVelas['en_curso'] }
          if (tipo === 'error') this.error = (datos as { mensaje?: string }).mensaje ?? 'Error del backend'
        },
      })
      tiempoReal.iniciar()
    },
    async refrescar() {
      try {
        const c = this.clave
        const [estado, velas, decisiones, operaciones, metricas, errores, bitacora, verificacion] = await Promise.all([
          pedir<Estado>(c, '/estado'),
          pedir<RespuestaVelas>(c, '/velas?limite=300'),
          pedir<DecisionResumen[]>(c, '/decisiones?limite=200&solo_candidatas=true'),
          pedir<OperacionCerrada[]>(c, '/operaciones'),
          pedir<Metricas>(c, '/metricas'),
          pedir<ErrorRegistrado[]>(c, '/errores?limite=50'),
          pedir<RegistroBitacora[]>(c, '/bitacora?limite=1000'),
          pedir<VerificacionBitacora>(c, '/bitacora/verificar'),
        ])
        Object.assign(this, { estado, velas, decisiones, operaciones, metricas, errores, verificacion })
        this.bitacora = bitacora.slice(-30).reverse()
        if (!this.seleccionada && decisiones[0]) await this.ver(decisiones[0].open_time)
      } catch (e) {
        this.manejar(e)
      }
    },
    async ver(openTime: number) {
      try {
        this.seleccionada = await pedir<DecisionDetalle>(this.clave, `/decisiones/${openTime}`)
      } catch (e) {
        this.manejar(e)
      }
    },
    async ciclo() {
      await this.accion(async () => {
        const r = await pedir<RespuestaSimple>(this.clave, '/ciclo', { metodo: 'POST' })
        if (r.ok) this.mensaje = r.mensaje
        else this.error = r.mensaje
        this.seleccionada = null
      })
    },
    async control(accion: Control['accion']) {
      await this.accion(async () => {
        const r = await pedir<RespuestaSimple>(this.clave, '/control', { metodo: 'POST', cuerpo: { accion, confirmar: true } })
        this.mensaje = r.mensaje
      })
    },
    async accion(f: () => Promise<void>) {
      this.ocupado = true
      this.mensaje = ''
      this.error = ''
      try {
        await f()
        await this.refrescar()
      } catch (e) {
        this.manejar(e)
      } finally {
        this.ocupado = false
      }
    },
    manejar(e: unknown) {
      if (e instanceof ErrorApi && (e.estado === 401 || e.estado === 403) && e.codigo !== 'modo_real_bloqueado') {
        this.salir()
        this.error = e.message
      } else {
        this.error = e instanceof ErrorApi ? e.message : 'Error inesperado; revisa la consola del backend.'
      }
    },
  },
})
