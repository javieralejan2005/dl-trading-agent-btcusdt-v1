<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  CandlestickSeries,
  createChart,
  HistogramSeries,
  LineSeries,
  type IChartApi,
  type ISeriesApi,
  type SeriesType,
  type UTCTimestamp,
} from 'lightweight-charts'
import type { RespuestaVelas } from '@/api/cliente'

/** Velas CERRADAS + SMA20/SMA50/Bollinger/VWAP en el precio; RSI y MACD en paneles. La vela en curso va aparte. */
const props = defineProps<{ datos: RespuestaVelas | null }>()
const cont = ref<HTMLDivElement | null>(null)
let chart: IChartApi | null = null
const s: Record<string, ISeriesApi<SeriesType>> = {}

function color(v: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(v).trim() || '#888'
}

function dibujar() {
  const d = props.datos
  if (!chart || !d) return
  const t = (i: number) => d.velas[i]!.t as UTCTimestamp
  const linea = (k: keyof RespuestaVelas['indicadores']) =>
    d.indicadores[k].flatMap((v, i) => (v === null ? [] : [{ time: t(i), value: v }]))
  const velas = d.velas.map((v) => ({ time: v.t as UTCTimestamp, open: v.open, high: v.high, low: v.low, close: v.close }))
  s.velas!.setData(velas)
  s.encurso!.setData(
    d.en_curso
      ? [{ time: (Date.parse(d.en_curso.fecha) / 1000) as UTCTimestamp, open: d.en_curso.open, high: d.en_curso.high, low: d.en_curso.low, close: d.en_curso.close }]
      : [],
  )
  for (const k of ['sma20', 'sma50', 'bb_inf', 'bb_sup', 'vwap20', 'rsi14', 'macd', 'macd_senal'] as const) s[k]!.setData(linea(k))
  s.macd_hist!.setData(
    d.indicadores.macd_hist.flatMap((v, i) => (v === null ? [] : [{ time: t(i), value: v, color: v >= 0 ? '#1a7f3780' : '#cf222e80' }])),
  )
  chart.timeScale().fitContent()
}

onMounted(() => {
  if (!cont.value) return
  chart = createChart(cont.value, {
    autoSize: true,
    layout: { background: { color: 'transparent' }, textColor: color('--texto-suave'), panes: { separatorColor: color('--borde') } },
    grid: { vertLines: { color: color('--borde') + '55' }, horzLines: { color: color('--borde') + '55' } },
    timeScale: { timeVisible: true, secondsVisible: false },
    localization: { locale: 'es-MX' },
  })
  s.velas = chart.addSeries(CandlestickSeries, { upColor: '#1a7f37', downColor: '#cf222e', borderVisible: false, wickUpColor: '#1a7f37', wickDownColor: '#cf222e' })
  s.encurso = chart.addSeries(CandlestickSeries, { upColor: '#8c959f', downColor: '#8c959f', borderVisible: true, borderColor: '#8c959f', title: 'en curso (no decide)' })
  s.sma20 = chart.addSeries(LineSeries, { color: '#0969da', lineWidth: 1, title: 'SMA20' })
  s.sma50 = chart.addSeries(LineSeries, { color: '#bf8700', lineWidth: 2, title: 'SMA50' })
  s.bb_inf = chart.addSeries(LineSeries, { color: '#8250df', lineWidth: 1, lineStyle: 2 })
  s.bb_sup = chart.addSeries(LineSeries, { color: '#8250df', lineWidth: 1, lineStyle: 2, title: 'Bollinger' })
  s.vwap20 = chart.addSeries(LineSeries, { color: '#bc4c00', lineWidth: 1, lineStyle: 1, title: 'VWAP20' })
  s.rsi14 = chart.addSeries(LineSeries, { color: '#8250df', lineWidth: 1, title: 'RSI14' }, 1)
  s.macd = chart.addSeries(LineSeries, { color: '#0969da', lineWidth: 1, title: 'MACD' }, 2)
  s.macd_senal = chart.addSeries(LineSeries, { color: '#bf8700', lineWidth: 1, title: 'señal' }, 2)
  s.macd_hist = chart.addSeries(HistogramSeries, {}, 2)
  const panes = chart.panes()
  panes[0]?.setHeight(300)
  panes[1]?.setHeight(90)
  panes[2]?.setHeight(110)
  dibujar()
})
watch(() => props.datos, dibujar)
onBeforeUnmount(() => chart?.remove())
</script>

<template>
  <figure class="grafico">
    <figcaption>
      BTC/USDT — velas cerradas con SMA20, SMA50, Bollinger(20, 2) y VWAP20 · RSI14 (Wilder) · MACD(12, 26, 9)
      <span v-if="datos?.en_curso" class="en-curso" data-test="en-curso">vela en curso (no se usa para decidir)</span>
    </figcaption>
    <div ref="cont" class="lienzo" data-test="grafico" />
    <p v-if="!datos" class="vacio">Cargando velas…</p>
  </figure>
</template>

<style scoped>
.grafico {
  margin: 0;
  background: var(--superficie);
  border: 1px solid var(--borde);
  border-radius: 8px;
  padding: 0.75rem;
  min-width: 0;
}
figcaption {
  font-weight: 600;
  font-size: 0.9rem;
  margin-bottom: 0.4rem;
}
.lienzo {
  width: 100%;
  height: 520px;
}
.en-curso {
  margin-left: 0.5rem;
  font-weight: 400;
  color: var(--texto-suave);
  border: 1px dashed var(--borde);
  padding: 0 0.4rem;
  border-radius: 4px;
}
.vacio {
  color: var(--texto-suave);
}
</style>
