<script setup lang="ts">
import { computed } from 'vue'
import type { DecisionDetalle } from '@/api/cliente'

/** «Reflejo»: cómo se llegó a la decisión — agentes, acuerdos/conflictos, coordinación, riesgo, tamaño y orden. */
const props = defineProps<{ decision: DecisionDetalle | null }>()

interface Agente {
  rol: string
  voto: string
  confianza: number
  razon: string
  evidencia: string[]
  valido: boolean
  latencia_ms: number | null
  prompt_version: string
  prompt_sha256: string
  alertas: string[]
}
interface Coordinacion {
  veredicto: string
  puntuacion: number
  respaldo: boolean
  veto_fuerte: string | null
  pesos: Record<string, number>
  acuerdos: string[]
  conflictos: string[]
  explicacion: string
}
const t = computed(() => (props.decision?.traza ?? {}) as Record<string, unknown>)
const voto = computed(() => (t.value.voto ?? null) as { agentes?: Agente[]; coordinacion?: Coordinacion } | null)
const chequeos = computed(() => (t.value.chequeos_riesgo ?? []) as { nombre: string; ok: boolean; detalle: string }[])
const tamano = computed(() => t.value.tamano as Record<string, number | string | null> | null)
const orden = computed(() => t.value.orden as Record<string, number | string | null> | null)
const modelo = computed(() => t.value.modelo as { nombre: string; usable: boolean; p: number | null; umbral: number | null } | null)
const velas = computed(() => t.value.velas as { desde: string; hasta: string; n: number; sha256: string } | null)
const f = (x: unknown, d = 2) => (typeof x === 'number' ? x.toFixed(d) : '—')
</script>

<template>
  <section class="reflejo" data-test="reflejo">
    <h3>Reflejo de la decisión</h3>
    <p v-if="!decision" class="vacio">Selecciona una decisión de la tabla.</p>
    <template v-else>
      <p>
        Vela <strong>{{ decision.fecha }}</strong> (UTC) → <strong data-test="reflejo-accion">{{ decision.accion }}</strong> —
        {{ decision.motivo }} · bitácora #{{ decision.bitacora_seq }}
      </p>
      <p class="pequeno" v-if="velas">
        Velas usadas: {{ velas.n }} cerradas ({{ velas.desde }} → {{ velas.hasta }}) · sha256 {{ velas.sha256.slice(0, 12) }}… ·
        modelo {{ modelo?.nombre }} ({{ modelo?.usable ? 'utilizable' : 'NO utilizable: solo informativo' }}) p={{ f(modelo?.p, 3) }}
      </p>
      <div v-if="voto?.agentes" class="tabla">
        <table data-test="tabla-agentes">
          <thead>
            <tr><th>Agente</th><th>Voto</th><th>Confianza</th><th>Peso</th><th>Razón y evidencia</th><th>Prompt</th><th>Latencia</th></tr>
          </thead>
          <tbody>
            <tr v-for="a in voto.agentes" :key="a.rol" :class="a.voto">
              <td>{{ a.rol }}<span v-if="a.rol === 'sentimiento'" class="pequeno"> (proxy precio/volumen)</span></td>
              <td><strong>{{ a.voto }}</strong><span v-if="!a.valido"> ⚠️ fallo</span></td>
              <td>{{ f(a.confianza) }}</td>
              <td>{{ f(voto.coordinacion?.pesos[a.rol]) }}</td>
              <td>
                {{ a.razon }}
                <ul v-if="a.evidencia.length"><li v-for="e in a.evidencia" :key="e">{{ e }}</li></ul>
                <span v-if="a.alertas.length" class="alerta">⚠️ texto filtrado por seguridad</span>
              </td>
              <td class="pequeno">v{{ a.prompt_version }} · {{ a.prompt_sha256.slice(0, 8) }}</td>
              <td>{{ a.latencia_ms == null ? '—' : Math.round(a.latencia_ms) + ' ms' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="voto?.coordinacion" class="coord">
        <p><strong>Coordinador (determinista):</strong> {{ voto.coordinacion.explicacion }}</p>
        <p v-if="voto.coordinacion.respaldo" class="alerta">Todos los agentes se abstuvieron: decisión determinista de respaldo.</p>
        <p v-if="voto.coordinacion.acuerdos.length">Acuerdos: {{ voto.coordinacion.acuerdos.join(' · ') }}</p>
        <p v-if="voto.coordinacion.conflictos.length">Conflictos: {{ voto.coordinacion.conflictos.join(' · ') }}</p>
      </div>
      <div v-if="chequeos.length" class="chequeos">
        <strong>Riesgo determinista (veto vinculante):</strong>
        <span v-for="c in chequeos" :key="c.nombre" :class="c.ok ? 'ok' : 'error'">{{ c.ok ? '✓' : '✗' }} {{ c.nombre }}</span>
      </div>
      <p v-if="tamano" class="pequeno">
        Tamaño {{ tamano.metodo }}: {{ f(tamano.cantidad, 6) }} BTC · riesgo {{ f(tamano.riesgo_pct) }} % · SL {{ f(tamano.sl) }} · TP {{ f(tamano.tp) }}
        · RR neto {{ f(tamano.rr_neto) }} · acierto de equilibrio {{ f(Number(tamano.acierto_equilibrio) * 100, 1) }} %
      </p>
      <p v-if="orden" data-test="reflejo-orden">
        Orden Paper: {{ orden.lado }} {{ orden.tipo }} {{ f(orden.cantidad, 6) }} BTC · SL {{ f(orden.sl) }} · TP {{ f(orden.tp) }} (ejecución en la apertura siguiente)
      </p>
    </template>
  </section>
</template>

<style scoped>
.reflejo {
  background: var(--superficie);
  border: 1px solid var(--borde);
  border-radius: 8px;
  padding: 0.75rem;
  min-width: 0;
}
h3 {
  margin-top: 0;
}
.pequeno {
  font-size: 0.8rem;
  color: var(--texto-suave);
}
.tabla {
  overflow-x: auto;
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
  vertical-align: top;
}
tr.vetar td:nth-child(2) {
  color: var(--peligro);
}
tr.confirmar td:nth-child(2) {
  color: var(--ok);
}
ul {
  margin: 0.2rem 0 0;
  padding-left: 1rem;
  color: var(--texto-suave);
}
.chequeos {
  display: flex;
  flex-wrap: wrap;
  gap: 0.6rem;
  font-size: 0.85rem;
  margin: 0.5rem 0;
}
.alerta {
  color: var(--aviso-texto);
}
.vacio {
  color: var(--texto-suave);
}
</style>
