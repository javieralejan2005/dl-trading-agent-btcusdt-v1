// Capturas de la UI con Playwright (escritorio y móvil) → docs/capturas/
// Requiere backend y frontend corriendo; la clave llega por CAPTURA_API_KEY (nunca VITE_*).
import { chromium } from '@playwright/test'

const DIRECCION = process.env.CAPTURA_URL ?? 'http://127.0.0.1:8000'
const CLAVE = process.env.CAPTURA_API_KEY ?? ''
const SALIDA = new URL('../../docs/capturas/', import.meta.url).pathname

const navegador = await chromium.launch()
async function sesion(viewport, nombre, acciones) {
  const p = await navegador.newPage({ viewport, colorScheme: 'light' })
  await p.goto(DIRECCION)
  await acciones(p)
  const ancho = await p.evaluate(() => document.documentElement.scrollWidth)
  if (ancho > viewport.width) throw new Error(`${nombre}: desbordamiento horizontal (${ancho}px > ${viewport.width}px)`)
  await p.screenshot({ path: `${SALIDA}${nombre}.png`, fullPage: true })
  await p.close()
  console.log(`docs/capturas/${nombre}.png`)
}
const entrar = async (p, clave = CLAVE) => {
  await p.fill('[data-test="clave"]', clave)
  await p.click('[data-test="entrar"]')
}
// espera datos reales: filas en la tabla de decisiones, WebSocket conectado y sin «Cargando…»
const listo = async (p) => {
  await p.waitForSelector('[data-test="tabla-decisiones"] tbody tr')
  await p.waitForFunction(() => document.querySelector('[data-test="conexion"]')?.textContent?.includes('En vivo'))
  await p.waitForFunction(() => !document.querySelector('[data-test="cargando"]'))
  await p.waitForTimeout(1000)
}

await sesion({ width: 1280, height: 800 }, '01_acceso', async () => {})
await sesion({ width: 1280, height: 800 }, '02_clave_incorrecta', async (p) => {
  await entrar(p, 'clave-equivocada')
  await p.waitForSelector('[data-test="error-acceso"]')
})
await sesion({ width: 1440, height: 900 }, '03_panel', async (p) => {
  await entrar(p)
  await listo(p)
  await p.waitForSelector('[data-test="tabla-agentes"]')
})
await sesion({ width: 1280, height: 900 }, '04_confirmar_kill_switch', async (p) => {
  await entrar(p)
  await listo(p)
  await p.click('[data-test="kill"]')
  await p.waitForSelector('[data-test="confirmacion"]')
})
await sesion({ width: 390, height: 844 }, '05_movil', async (p) => {
  await entrar(p)
  await listo(p)
})
await navegador.close()
