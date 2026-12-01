<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Control } from '@/api/cliente'
import { useAgenteStore } from '@/stores/agente'
import GraficoVelas from './GraficoVelas.vue'
import PanelReflejo from './PanelReflejo.vue'

const agente = useAgenteStore()
const e = computed(() => agente.estado!)
const m = computed(() => agente.metricas?.paper)
const confirmando = ref<Control['accion'] | null>(null)

const usd = (v: number | null | undefined) =>
  v == null ? '—' : v.toLocaleString('es-MX', { style: 'currency', currency: 'USD', maximumFractionDigits: 2 })
const pct = (v: number | null | undefined, d = 2) => (v == null ? '—' : `${(v * 100).toFixed(d)} %`)
const num = (v: number | null | undefined, d = 2) => (v == null ? '—' : v.toFixed(d))

const TEXTOS: Record<Control['accion'], string> = {
  pausar: 'El agente dejará de abrir posiciones. Las abiertas conservan su SL/TP.',
  reanudar: 'El agente volverá a evaluar entradas en la próxima vela cerrada.',
  kill_switch: 'KILL SWITCH: bloquea entradas y cancela entradas pendientes. Las posiciones abiertas conservan su SL/TP. Solo se rearma con una acción humana.',
  rearmar: 'Rearma el agente tras un kill switch o una pausa por drawdown. Confirma que revisaste la causa.',
}
async function confirmar() {
  if (confirmando.value) await agente.control(confirmando.value)
  confirmando.value = null
}
const ETIQUETA_CONEXION: Record<string, string> = {
  ws: '● En vivo (WebSocket)',
  conectando: '◌ Conectando…',
  reconectando: '◌ Reconectando…',
  sondeo: '◐ Respaldo por sondeo',
  detenido: '○ Sin conexión',
}
</script>

<template>
  <div class="panel">
    <div v-if="!e.modelo.usable" class="aviso" data-test="modo-regla">
      Modo <strong>regla técnica + riesgo</strong>: el modelo ({{ e.modelo.nombre }}, {{ e.modelo.version }}) no superó a las líneas base
      fuera de muestra y no decide (ver docs/MODELO.md). Los agentes de IA solo confirman o vetan.
    </div>
    <div v-if="e.modo_datos === 'replay'" class="aviso replay" data-test="aviso-replay">
      REPLAY: velas históricas cerradas (fixtures locales, sin internet). Reloj simulado: {{ e.replay_reloj ?? '—' }} UTC.
    </div>

    <section class="controles" aria-label="Controles">
      <span class="estado" :class="e.estado" data-test="estado">Estado: {{ e.estado }}</span>
      <span class="conexion" :class="agente.conexion" data-test="conexion" :title="agente.conexionDetalle">{{ ETIQUETA_CONEXION[agente.conexion] }}</span>
      <button data-test="ciclo" :disabled="agente.ocupado" @click="agente.ciclo()">
        {{ agente.ocupado ? 'Procesando…' : e.modo_datos === 'replay' ? 'Avanzar una vela (replay)' : 'Ejecutar ciclo ahora' }}
      </button>
      <button data-test="pausar" :disabled="agente.ocupado || e.estado !== 'activo'" @click="confirmando = 'pausar'">Pausar</button>
      <button data-test="reanudar" :disabled="agente.ocupado || e.estado !== 'pausado'" @click="confirmando = 'reanudar'">Reanudar</button>
      <button class="peligro" data-test="kill" :disabled="agente.ocupado || e.kill_switch" @click="confirmando = 'kill_switch'">Kill switch</button>
      <button data-test="rearmar" :disabled="agente.ocupado || !e.kill_switch" @click="confirmando = 'rearmar'">Rearmar</button>
      <button class="secundario" @click="agente.refrescar()">Actualizar</button>
      <button class="secundario" @click="agente.salir()">Salir</button>
    </section>
    <p v-if="agente.mensaje" class="ok" role="status" data-test="mensaje">{{ agente.mensaje }}</p>
    <p v-if="agente.error" class="error" role="alert" data-test="error">{{ agente.error }}</p>

    <div v-if="confirmando" class="modal" role="dialog" aria-modal="true" data-test="confirmacion">
      <div class="caja">
        <h3>¿Confirmas «{{ confirmando }}»?</h3>
        <p>{{ TEXTOS[confirmando] }}</p>
        <div class="botones">
          <button class="secundario" @click="confirmando = null">Cancelar</button>
          <button :class="{ peligro: confirmando === 'kill_switch' }" data-test="confirmar" @click="confirmar()">Sí, {{ confirmando }}</button>
        </div>
      </div>
    </div>

    <section class="tarjetas">
      <article>
        <h3>Activo y dato</h3>
        <p class="grande">{{ e.simbolo }} · {{ e.temporalidad }}</p>
        <p>Última vela cerrada: <strong data-test="ultima-vela">{{ e.ultima_vela ?? '—' }}</strong> UTC</p>
        <p>Fuente: {{ e.fuente.descripcion }}</p>
        <p v-if="e.proxima_ejecucion">Próximo ciclo: {{ e.proxima_ejecucion }} UTC</p>
      </article>
      <article>
        <h3>Posición (bracket)</h3>
        <template v-if="e.posicion">
          <p class="grande">{{ e.posicion.cantidad.toFixed(6) }} BTC</p>
          <p>Entrada {{ usd(e.posicion.precio_entrada) }} · SL {{ usd(e.posicion.sl) }} · TP {{ usd(e.posicion.tp) }}</p>
          <p>{{ e.posicion.velas }} / {{ e.posicion.horizonte_velas }} velas</p>
        </template>
        <p v-else-if="e.pendiente">Entrada pendiente: {{ e.pendiente.cantidad }} BTC (SL {{ usd(e.pendiente.sl) }}, TP {{ usd(e.pendiente.tp) }})</p>
        <p v-else class="grande">Sin posición</p>
      </article>
      <article>
        <h3>Patrimonio Paper</h3>
        <p class="grande" data-test="patrimonio">{{ usd(e.cartera.patrimonio ?? e.cartera.efectivo) }}</p>
        <p>Efectivo {{ usd(e.cartera.efectivo) }} · pico {{ usd(e.cartera.pico) }}</p>
        <p>Costos: escenario {{ e.costos.escenario }} (taker {{ pct(Number(e.costos.taker)) }}, deslizamiento {{ pct(Number(e.costos.deslizamiento)) }})</p>
      </article>
      <article>
        <h3>Riesgo</h3>
        <p>Pérdida diaria máx. {{ e.riesgo.perdida_diaria_max_pct }} % · DD máx. {{ e.riesgo.drawdown_max_pct }} %</p>
        <p>Racha máx. {{ e.riesgo.racha_perdidas_max }} (actual {{ e.cartera.racha_perdidas }}) · posiciones máx. {{ e.riesgo.posiciones_max }}</p>
        <p>Tamaño: {{ e.riesgo.modo_tamano }} (fijo {{ e.riesgo.riesgo_fijo_pct }} %, Kelly ×{{ e.riesgo.kelly_fraccion }} tras {{ e.riesgo.kelly_min_operaciones }} ops)</p>
      </article>
      <article data-test="metricas">
        <h3>Métricas Paper (con costos)</h3>
        <p>Operaciones {{ m?.operaciones ?? 0 }} · win rate {{ pct(m?.win_rate) }} [Wilson {{ pct(m?.wilson_inf, 0) }}–{{ pct(m?.wilson_sup, 0) }}]</p>
        <p>Expectativa {{ num(m?.expectativa_r) }} R · PF {{ num(m?.profit_factor) }} · RR neto {{ num(m?.rr_neto) }}</p>
        <p>DD máx. {{ pct(m?.drawdown_max) }} · Sharpe {{ num(m?.sharpe) }} · acierto de equilibrio {{ pct(m?.acierto_equilibrio) }}</p>
      </article>
    </section>

    <GraficoVelas :datos="agente.velas" />

    <section class="dos">
      <div>
        <h3>Decisiones candidatas ({{ agente.decisiones.length }})</h3>
        <div class="tabla">
          <table data-test="tabla-decisiones">
            <thead><tr><th>Vela (UTC)</th><th>Acción</th><th>Motivo</th></tr></thead>
            <tbody>
              <tr
                v-for="d in agente.decisiones"
                :key="d.open_time"
                :class="{ sel: agente.seleccionada?.open_time === d.open_time }"
                tabindex="0"
                @click="agente.ver(d.open_time)"
                @keydown.enter="agente.ver(d.open_time)"
              >
                <td>{{ d.fecha }}</td><td><strong>{{ d.accion }}</strong></td><td>{{ d.motivo }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
      <PanelReflejo :decision="agente.seleccionada" />
    </section>

    <section class="dos">
      <div>
        <h3>Operaciones cerradas ({{ agente.operaciones.length }})</h3>
        <div class="tabla">
          <table>
            <thead><tr><th>Entrada</th><th>Salida</th><th>Motivo</th><th>PnL neto</th><th>R</th></tr></thead>
            <tbody>
              <tr v-for="o in agente.operaciones" :key="o.clave">
                <td>{{ usd(o.precio_entrada) }}</td><td>{{ usd(o.precio_salida) }}</td><td>{{ o.motivo_salida }}</td>
                <td :class="o.pnl_neto > 0 ? 'ok' : 'error'">{{ usd(o.pnl_neto) }}</td><td>{{ num(o.r) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
      <div>
        <h3>
          Bitácora inmutable
          <span v-if="agente.verificacion" :class="agente.verificacion.ok ? 'ok' : 'error'" data-test="verificacion">
            {{ agente.verificacion.ok ? '✓' : '✗' }} {{ agente.verificacion.detalle }}
          </span>
        </h3>
        <div class="tabla">
          <table>
            <thead><tr><th>#</th><th>Tipo</th><th>Hash</th></tr></thead>
            <tbody>
              <tr v-for="b in agente.bitacora" :key="b.seq"><td>{{ b.seq }}</td><td>{{ b.tipo }}</td><td><code>{{ b.hash.slice(0, 16) }}…</code></td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </section>

    <section>
      <h3>Errores y eventos ({{ agente.errores.length }})</h3>
      <div class="tabla">
        <table data-test="tabla-errores">
          <thead><tr><th>Fecha (UTC)</th><th>Código</th><th>Mensaje</th></tr></thead>
          <tbody>
            <tr v-for="x in agente.errores" :key="x.id"><td>{{ x.ts }}</td><td><code>{{ x.codigo }}</code></td><td>{{ x.mensaje }}</td></tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.panel {
  display: grid;
  gap: 1rem;
  min-width: 0;
}
.panel > * {
  min-width: 0;
}
.aviso {
  background: var(--aviso-fondo);
  border: 1px solid var(--aviso-borde);
  padding: 0.5rem 0.75rem;
  border-radius: 6px;
}
.aviso.replay {
  background: var(--replay-fondo);
  border-color: var(--replay);
}
.controles {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
}
.estado,
.conexion {
  font-weight: 700;
  padding: 0.3rem 0.6rem;
  border-radius: 6px;
  background: var(--superficie);
  border: 1px solid var(--borde);
}
.estado.activo,
.conexion.ws {
  color: var(--ok);
}
.estado.pausado,
.conexion.sondeo,
.conexion.reconectando {
  color: var(--aviso-texto);
}
.estado.kill_switch {
  color: var(--peligro);
}
.tarjetas {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(230px, 100%), 1fr));
  gap: 0.75rem;
}
.tarjetas article {
  background: var(--superficie);
  border: 1px solid var(--borde);
  border-radius: 8px;
  padding: 0.75rem;
}
.tarjetas h3 {
  margin: 0 0 0.3rem;
  font-size: 0.8rem;
  color: var(--texto-suave);
  text-transform: uppercase;
}
.tarjetas p {
  margin: 0.2rem 0;
  font-size: 0.88rem;
}
.grande {
  font-size: 1.3rem !important;
  font-weight: 700;
}
.dos {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(420px, 100%), 1fr));
  gap: 0.75rem;
}
.dos > * {
  min-width: 0;
}
.tabla {
  overflow: auto;
  max-height: 380px;
  border: 1px solid var(--borde);
  border-radius: 8px;
  background: var(--superficie);
}
table {
  border-collapse: collapse;
  width: 100%;
  font-size: 0.85rem;
}
th,
td {
  text-align: left;
  padding: 0.35rem 0.5rem;
  border-bottom: 1px solid var(--borde);
}
th {
  position: sticky;
  top: 0;
  background: var(--superficie);
}
tbody tr[tabindex] {
  cursor: pointer;
}
tr.sel td {
  background: var(--replay-fondo);
}
.modal {
  position: fixed;
  inset: 0;
  background: rgb(0 0 0 / 45%);
  display: grid;
  place-items: center;
  z-index: 10;
  padding: 1rem;
}
.caja {
  background: var(--superficie);
  border-radius: 8px;
  padding: 1.25rem;
  max-width: 440px;
}
.botones {
  display: flex;
  justify-content: flex-end;
  gap: 0.5rem;
}
</style>
