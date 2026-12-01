<script setup lang="ts">
import { ref } from 'vue'
import { useAgenteStore } from '@/stores/agente'

const agente = useAgenteStore()
const clave = ref('')

async function enviar() {
  if (!clave.value.trim()) return
  await agente.entrar(clave.value.trim())
  clave.value = '' // no se conserva en el formulario
}
</script>

<template>
  <section class="acceso">
    <h2>Acceso</h2>
    <p>
      Escribe la clave API del servidor (<code>AGENT_API_KEY</code>). Se guarda <strong>solo en memoria</strong>: al
      recargar la página tendrás que escribirla de nuevo.
    </p>
    <form @submit.prevent="enviar">
      <label for="clave">Clave API</label>
      <input
        id="clave"
        v-model="clave"
        data-test="clave"
        type="password"
        autocomplete="off"
        placeholder="Clave del servidor"
        required
      />
      <button type="submit" data-test="entrar">Entrar</button>
    </form>
    <p v-if="agente.error" class="error" role="alert" data-test="error-acceso">{{ agente.error }}</p>
  </section>
</template>

<style scoped>
.acceso {
  max-width: 420px;
  margin: 3rem auto;
  background: var(--superficie);
  border: 1px solid var(--borde);
  border-radius: 8px;
  padding: 1.5rem;
}
form {
  display: grid;
  gap: 0.5rem;
}
input {
  padding: 0.55rem;
  font: inherit;
  border: 1px solid var(--borde);
  border-radius: 6px;
  background: var(--fondo);
  color: var(--texto);
}
</style>
