<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Control } from '@/api/cliente'
import { useAgenteStore } from '@/stores/agente'
import GraficaLinea from './GraficaLinea.vue'

const agente = useAgenteStore()
const e = computed(() => agente.estado!)
const d = computed(() => e.value.ultima_decision)
const confirmando = ref<Control['accion'] | null>(null)

const usd = (v: number | null | undefined) =>
  v == null ? '—' : v.toLocaleString('es-MX', { style: 'currency', currency: 'USD', maximumFractionDigits: 2 })
const pct = (v: number | null | undefined, dec = 2) => (v == null ? '—' : `${(v * 100).toFixed(dec)} %`)

const TEXTOS: Record<Control['accion'], string> = {
  iniciar: 'El agente volverá a tomar decisiones en el próximo ciclo.',
  pausar: 'El agente dejará de tomar nuevas decisiones. Las órdenes pendientes se mantienen.',
  detener: 'Se cancelan las órdenes pendientes y se aplica la política de parada configurada.',
}

async function confirmar() {
  if (confirmando.value) await agente.control(confirmando.value)
  confirmando.value = null
}

const precios = computed(() => agente.velas.map((v) => ({ x: v.fecha, y: v.close })))
const patrimonio = computed(() => agente.patrimonio.map((p) => ({ x: p.fecha, y: p.patrimonio })))
</script>

<template>
  <div class="panel">
    <div v-if="e.modelo.provisional" class="aviso" data-test="provisional">
      ⚠️ Modelo <strong>PROVISIONAL</strong> ({{ e.modelo.version }}): sus resultados no son finales.
    </div>
    <div v-if="e.modo_datos === 'replay'" class="aviso replay" data-test="aviso-replay">
      REPLAY: velas históricas cerradas; no son datos en vivo. Reloj simulado: {{ e.replay_reloj ?? '—' }}
    </div>

    <section class="controles" aria-label="Controles">
      <span class="estado" :class="e.estado" data-test="estado">Estado: {{ e.estado }}</span>
      <button data-test="ciclo" :disabled="agente.ocupado" @click="agente.ciclo()">
        {{ e.modo_datos === 'replay' ? 'Avanzar un día (replay)' : 'Ejecutar ciclo ahora' }}
      </button>
      <button data-test="iniciar" :disabled="agente.ocupado || e.estado === 'activo'" @click="confirmando = 'iniciar'">
        Iniciar
      </button>
      <button data-test="pausar" :disabled="agente.ocupado || e.estado !== 'activo'" @click="confirmando = 'pausar'">
        Pausar
      </button>
      <button
        class="peligro"
        data-test="detener"
        :disabled="agente.ocupado || e.estado === 'detenido'"
        @click="confirmando = 'detener'"
      >
        Detener
      </button>
      <button class="secundario" @click="agente.refrescar()">Actualizar</button>
      <button class="secundario" @click="agente.salir()">Salir</button>
    </section>
    <p v-if="e.motivo_estado" class="motivo-estado">{{ e.motivo_estado }}</p>
    <p v-if="agente.mensaje" class="ok" role="status" data-test="mensaje">{{ agente.mensaje }}</p>
    <p v-if="agente.error" class="error" role="alert" data-test="error">{{ agente.error }}</p>

    <div v-if="confirmando" class="modal" role="dialog" aria-modal="true" data-test="confirmacion">
      <div class="caja">
        <h3>¿Confirmas «{{ confirmando }}»?</h3>
        <p>{{ TEXTOS[confirmando] }}</p>
        <div class="botones">
          <button class="secundario" @click="confirmando = null">Cancelar</button>
          <button :class="{ peligro: confirmando === 'detener' }" data-test="confirmar" @click="confirmar()">
            Sí, {{ confirmando }}
          </button>
        </div>
      </div>
    </div>

    <section class="tarjetas">
      <article>
        <h3>Activo y dato</h3>
        <p class="grande">{{ e.simbolo }}</p>
        <p>Última vela cerrada: <strong data-test="ultima-vela">{{ e.ultima_vela ?? '—' }}</strong></p>
        <p v-if="e.proxima_ejecucion">Próximo ciclo: {{ e.proxima_ejecucion }} UTC</p>
      </article>
      <article>
        <h3>Pronóstico</h3>
        <p class="grande">{{ d ? pct(d.pronostico, 3) : '—' }}</p>
        <p>Umbral δ = {{ pct(e.modelo.delta, 2) }} · señal: <strong>{{ d?.senal_modelo ?? '—' }}</strong></p>
        <p>SMA20: {{ d ? pct(d.distancia_sma20) : '—' }} · Volatilidad 20: {{ d ? pct(d.volatilidad_20) : '—' }}</p>
      </article>
      <article>
        <h3>Acción</h3>
        <p class="grande" data-test="decision">{{ d?.decision_final ?? '—' }}</p>
        <p>Propuesta LLM: {{ d?.propuesta ?? '—' }} <span v-if="d && !d.llm_valido">(JSON inválido)</span></p>
        <p class="motivo">{{ d?.motivo }}</p>
        <p class="motivo" v-if="d">«{{ d.justificacion }}»</p>
      </article>
      <article>
        <h3>Riesgo</h3>
        <p>Exposición máx.: {{ e.riesgo.max_exposicion_pct }} % · pérdida diaria máx.: {{ e.riesgo.perdida_diaria_max_pct }} %</p>
        <p>Antigüedad máx. del dato: {{ e.riesgo.antiguedad_max_dato_horas }} h · costo: {{ pct(e.riesgo.costo_por_operacion) }}</p>
        <p>Detener: {{ e.riesgo.stop_policy }} · fallos seguidos: {{ e.riesgo.fallos_consecutivos }}</p>
      </article>
      <article>
        <h3>Posición y patrimonio</h3>
        <p class="grande" data-test="patrimonio">{{ usd(e.cartera.patrimonio_usdt) }}</p>
        <p>{{ e.cartera.btc.toFixed(6) }} BTC · {{ usd(e.cartera.efectivo_usdt) }} en efectivo</p>
        <p>Rendimiento: {{ e.cartera.rendimiento_pct == null ? '—' : e.cartera.rendimiento_pct.toFixed(2) + ' %' }}</p>
      </article>
    </section>

    <section class="graficas">
      <GraficaLinea titulo="Precio de cierre BTC/USDT" :puntos="precios" />
      <GraficaLinea titulo="Patrimonio Paper (USDT)" :puntos="patrimonio" color="var(--ok)" />
    </section>

    <section>
      <h3>Decisiones ({{ agente.decisiones.length }})</h3>
      <div class="tabla">
        <table data-test="tabla-decisiones">
          <thead>
            <tr>
              <th>Vela</th><th>Cierre</th><th>ŷ</th><th>Señal</th><th>LLM</th><th>Final</th><th>Latencia</th><th>Motivo</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="x in agente.decisiones" :key="x.open_time" :class="{ rechazada: x.rechazada }">
              <td>{{ x.fecha_vela }}</td>
              <td>{{ usd(x.cierre) }}</td>
              <td>{{ pct(x.pronostico, 3) }}</td>
              <td>{{ x.senal_modelo }}</td>
              <td>{{ x.propuesta }}{{ x.llm_valido ? '' : ' ⚠️' }}</td>
              <td><strong>{{ x.decision_final }}</strong></td>
              <td>{{ x.llm_latencia_ms == null ? '—' : `${Math.round(x.llm_latencia_ms)} ms` }}</td>
              <td>{{ x.motivo }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section>
      <h3>Órdenes Paper ({{ agente.ordenes.length }})</h3>
      <div class="tabla">
        <table>
          <thead>
            <tr><th>#</th><th>Lado</th><th>Estado</th><th>Precio</th><th>BTC</th><th>Costo</th><th>Motivo</th></tr>
          </thead>
          <tbody>
            <tr v-for="o in agente.ordenes" :key="o.id">
              <td>{{ o.id }}</td><td>{{ o.lado }}</td><td>{{ o.estado }}</td><td>{{ usd(o.precio) }}</td>
              <td>{{ o.cantidad_btc?.toFixed(6) ?? '—' }}</td><td>{{ usd(o.costo_usdt) }}</td><td>{{ o.motivo }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section>
      <h3>Errores y eventos ({{ agente.errores.length }})</h3>
      <div class="tabla">
        <table data-test="tabla-errores">
          <thead>
            <tr><th>Fecha (UTC)</th><th>Código</th><th>Mensaje</th></tr>
          </thead>
          <tbody>
            <tr v-for="x in agente.errores" :key="x.id">
              <td>{{ x.ts }}</td><td><code>{{ x.codigo }}</code></td><td>{{ x.mensaje }}</td>
            </tr>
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
.estado {
  font-weight: 700;
  padding: 0.3rem 0.6rem;
  border-radius: 6px;
  background: var(--superficie);
  border: 1px solid var(--borde);
}
.estado.activo {
  color: var(--ok);
}
.estado.pausado {
  color: var(--aviso-texto);
}
.estado.detenido {
  color: var(--peligro);
}
.motivo-estado {
  margin: 0;
  color: var(--texto-suave);
}
.tarjetas {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(220px, 100%), 1fr));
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
  font-size: 0.85rem;
  color: var(--texto-suave);
  text-transform: uppercase;
  letter-spacing: 0.03em;
}
.tarjetas p {
  margin: 0.2rem 0;
  font-size: 0.9rem;
}
.grande {
  font-size: 1.5rem !important;
  font-weight: 700;
}
.motivo {
  color: var(--texto-suave);
}
.graficas {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(300px, 100%), 1fr));
  gap: 0.75rem;
}
.tabla {
  overflow-x: auto;
  max-height: 420px;
  overflow-y: auto;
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
  white-space: nowrap;
}
td:last-child {
  white-space: normal;
  min-width: 240px;
}
th {
  position: sticky;
  top: 0;
  background: var(--superficie);
}
tr.rechazada td {
  background: var(--aviso-fondo);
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
  max-width: 420px;
}
.botones {
  display: flex;
  justify-content: flex-end;
  gap: 0.5rem;
}
</style>
