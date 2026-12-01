<script setup lang="ts">
import { computed } from 'vue'

/** Gráfica de línea en SVG (sin dependencias). `puntos` en orden cronológico. */
const props = defineProps<{
  titulo: string
  puntos: { x: string; y: number }[]
  formato?: (v: number) => string
  color?: string
}>()

const W = 640
const H = 200
const M = { i: 56, d: 8, s: 10, b: 24 }

const geo = computed(() => {
  const ys = props.puntos.map((p) => p.y)
  if (ys.length < 2) return null
  let min = Math.min(...ys)
  let max = Math.max(...ys)
  if (min === max) {
    min -= 1
    max += 1
  }
  const pad = (max - min) * 0.05
  min -= pad
  max += pad
  const x = (i: number) => M.i + (i * (W - M.i - M.d)) / (ys.length - 1)
  const y = (v: number) => M.s + ((max - v) * (H - M.s - M.b)) / (max - min)
  const d = ys.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ')
  const marcas = [max - pad, (max + min) / 2, min + pad].map((v) => ({ v, y: y(v) }))
  return { d, marcas, ultimo: { x: x(ys.length - 1), y: y(ys[ys.length - 1]!) } }
})
const fmt = (v: number) => (props.formato ? props.formato(v) : v.toLocaleString('es-MX', { maximumFractionDigits: 0 }))
</script>

<template>
  <figure class="grafica">
    <figcaption>{{ titulo }}</figcaption>
    <svg v-if="geo" :viewBox="`0 0 ${W} ${H}`" role="img" :aria-label="titulo" preserveAspectRatio="none">
      <g v-for="m in geo.marcas" :key="m.v">
        <line :x1="M.i" :x2="W - M.d" :y1="m.y" :y2="m.y" class="rejilla" />
        <text :x="M.i - 6" :y="m.y + 4" text-anchor="end" class="eje">{{ fmt(m.v) }}</text>
      </g>
      <path :d="geo.d" fill="none" :stroke="color ?? 'var(--acento)'" stroke-width="2" vector-effect="non-scaling-stroke" />
      <circle :cx="geo.ultimo.x" :cy="geo.ultimo.y" r="3.5" :fill="color ?? 'var(--acento)'" />
      <text :x="M.i" :y="H - 6" class="eje">{{ puntos[0]?.x }}</text>
      <text :x="W - M.d" :y="H - 6" text-anchor="end" class="eje">{{ puntos[puntos.length - 1]?.x }}</text>
    </svg>
    <p v-else class="vacio">Aún no hay datos suficientes (se necesitan al menos 2 puntos).</p>
  </figure>
</template>

<style scoped>
.grafica {
  margin: 0;
  background: var(--superficie);
  border: 1px solid var(--borde);
  border-radius: 8px;
  padding: 0.75rem;
  min-width: 0;
}
figcaption {
  font-weight: 600;
  margin-bottom: 0.4rem;
}
svg {
  width: 100%;
  height: 200px;
  display: block;
}
.rejilla {
  stroke: var(--borde);
  stroke-width: 1;
}
.eje {
  font-size: 11px;
  fill: var(--texto-suave);
}
.vacio {
  color: var(--texto-suave);
  font-size: 0.9rem;
}
</style>
