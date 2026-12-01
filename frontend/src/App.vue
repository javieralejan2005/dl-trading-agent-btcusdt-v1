<script setup lang="ts">
import { useAgenteStore } from '@/stores/agente'
import PantallaAcceso from '@/components/PantallaAcceso.vue'
import PanelAgente from '@/components/PanelAgente.vue'

const agente = useAgenteStore()
</script>

<template>
  <header class="encabezado">
    <h1>Agente BTC/USDT</h1>
    <span class="etiqueta-modo" data-test="modo">{{ agente.modo }}</span>
    <span v-if="agente.estado" class="etiqueta-datos" :class="agente.estado.modo_datos" data-test="modo-datos">{{
      agente.estado.modo_datos === 'replay' ? 'REPLAY' : 'DATOS REALES'
    }}</span>
  </header>
  <p class="descargo">Simulación con dinero virtual (PAPER). No se envían órdenes reales. No es asesoría financiera.</p>
  <main>
    <p v-if="agente.cargando" class="cargando" data-test="cargando">Cargando…</p>
    <PanelAgente v-if="agente.autenticado" />
    <PantallaAcceso v-else />
  </main>
</template>

<style scoped>
.encabezado {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.75rem;
  padding: 0 1rem;
}
h1 {
  font-size: 1.4rem;
}
.etiqueta-modo,
.etiqueta-datos {
  color: #fff;
  font-weight: 700;
  padding: 0.2rem 0.6rem;
  border-radius: 4px;
}
.etiqueta-modo {
  background: #9a6700;
}
.etiqueta-datos.replay {
  background: var(--replay);
}
.etiqueta-datos.real {
  background: #1a7f37;
}
.descargo {
  margin: 0 1rem 0.5rem;
  font-size: 0.85rem;
  color: var(--texto-suave);
}
main {
  padding: 0 1rem 2rem;
  max-width: 1400px;
  margin: 0 auto;
}
.cargando {
  color: var(--texto-suave);
}
</style>
