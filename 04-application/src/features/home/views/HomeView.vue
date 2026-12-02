<script setup lang="ts">
// external libraries imports
import { RouterLink } from 'vue-router';

// constants
const FEATURES = [
  {
    icon: 'fa-chart-column',
    color: 'text-up',
    title: 'Mide cuánto se puede mover el dólar',
    text: 'El rango probable de la TRM para cada uno de los próximos 10 días hábiles.',
  },
  {
    icon: 'fa-calendar-check',
    color: 'text-up',
    title: 'Elige el día para liquidar',
    text: 'Según si importas o exportas, tu monto y los días en que puedes liquidar.',
  },
  {
    icon: 'fa-lightbulb',
    color: 'text-up',
    title: 'Entiende el mercado en un vistazo',
    text: 'Petróleo, Nasdaq y otras monedas: qué subió, qué bajó y hacia dónde presiona el dólar.',
  },
];
</script>

<template>
  <div class="px-3 px-md-5 pt-5 pb-5">
    <section class="hero text-center mx-auto mb-5">
      <span
        class="hero-mark d-inline-flex align-items-center justify-content-center rounded-4 bg-brand-gradient mb-4"
        aria-hidden="true"
      >
        <i class="fas fa-chart-line"></i>
      </span>
      <h1 class="display-5 fw-bold tracking-tight text-body mb-3">
        Elige el mejor día para cambiar tus dólares
      </h1>
      <p class="lead text-secondary mb-4">
        Pulso TRM simula miles de escenarios del dólar para los próximos 10 días hábiles y te dice
        cuándo liquidar si importas o exportas. Se actualiza cada mañana.
      </p>
      <RouterLink
        :to="{ name: 'forecast.index' }"
        class="btn btn-brand btn-lg rounded-3 px-4 py-2 d-inline-flex align-items-center gap-2"
      >
        <i class="fas fa-chart-line" aria-hidden="true"></i>
        Planear operación
      </RouterLink>
    </section>

    <section class="mx-auto features">
      <h2 class="h5 fw-bold mb-3">Qué puedes hacer aquí</h2>
      <div class="row g-3">
        <div v-for="feature in FEATURES" :key="feature.title" class="col-md-4">
          <div class="app-card h-100">
            <div class="card-body p-4">
              <i
                class="fas fa-lg mb-3"
                :class="[feature.icon, feature.color]"
                aria-hidden="true"
              ></i>
              <h3 class="h6 fw-bold mb-2">{{ feature.title }}</h3>
              <p class="text-secondary small mb-0">{{ feature.text }}</p>
            </div>
          </div>
        </div>
      </div>
      <p class="text-secondary small text-center mt-4 mb-0">
        Prototipo académico del Proyecto Integrador de la Maestría en Ciencia de Datos y Analítica,
        Universidad EAFIT.
      </p>
    </section>
  </div>
</template>

<style scoped>
.hero {
  max-width: 720px;
}

.hero-mark {
  width: 64px;
  height: 64px;
  font-size: 1.6rem;
}

.features {
  max-width: 960px;
}
</style>
