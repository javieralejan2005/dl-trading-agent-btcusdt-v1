import { defineStore } from 'pinia'
import {
  ErrorApi,
  pedir,
  type Control,
  type Decision,
  type ErrorRegistrado,
  type Estado,
  type Orden,
  type PuntoPatrimonio,
  type RespuestaCiclo,
  type RespuestaControl,
  type VelaApi,
} from '@/api/cliente'

/**
 * Estado global de la UI. El modo es siempre PAPER: no existe modo real de órdenes.
 * La clave API solo vive en memoria: al recargar la página hay que volver a escribirla.
 */
export const useAgenteStore = defineStore('agente', {
  state: () => ({
    modo: 'PAPER' as const,
    clave: '',
    estado: null as Estado | null,
    decisiones: [] as Decision[],
    errores: [] as ErrorRegistrado[],
    patrimonio: [] as PuntoPatrimonio[],
    velas: [] as VelaApi[],
    ordenes: [] as Orden[],
    mensaje: '',
    error: '',
    ocupado: false,
  }),
  getters: {
    autenticado: (s) => s.clave !== '' && s.estado !== null,
  },
  actions: {
    async entrar(clave: string) {
      this.error = ''
      try {
        this.estado = await pedir<Estado>(clave, '/estado')
        this.clave = clave
        await this.refrescar()
      } catch (e) {
        this.clave = ''
        this.estado = null
        this.error = e instanceof ErrorApi ? e.message : 'Error inesperado al iniciar sesión.'
      }
    },
    salir() {
      this.$reset()
    },
    async refrescar() {
      try {
        const [estado, decisiones, errores, patrimonio, velas, ordenes] = await Promise.all([
          pedir<Estado>(this.clave, '/estado'),
          pedir<Decision[]>(this.clave, '/decisiones?limite=200'),
          pedir<ErrorRegistrado[]>(this.clave, '/errores?limite=100'),
          pedir<PuntoPatrimonio[]>(this.clave, '/patrimonio'),
          pedir<VelaApi[]>(this.clave, '/velas?limite=200'),
          pedir<Orden[]>(this.clave, '/ordenes?limite=100'),
        ])
        Object.assign(this, { estado, decisiones, errores, patrimonio, velas, ordenes })
      } catch (e) {
        this.manejar(e)
      }
    },
    async ciclo() {
      await this.accion(async () => {
        const r = await pedir<RespuestaCiclo>(this.clave, '/ciclo', { metodo: 'POST' })
        if (r.ok) this.mensaje = r.mensaje
        else this.error = r.mensaje
      })
    },
    async control(accion: Control['accion']) {
      await this.accion(async () => {
        const r = await pedir<RespuestaControl>(this.clave, '/control', {
          metodo: 'POST',
          cuerpo: { accion, confirmar: true },
        })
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
      if (e instanceof ErrorApi && (e.estado === 401 || e.estado === 403)) {
        this.salir()
        this.error = e.message
      } else {
        this.error = e instanceof ErrorApi ? e.message : 'Error inesperado; revisa la consola del backend.'
      }
    },
  },
})
