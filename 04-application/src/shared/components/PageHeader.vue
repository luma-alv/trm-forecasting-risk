<script setup lang="ts">
// external libraries imports
import { computed } from 'vue';
import { RouterLink, type RouteLocationRaw } from 'vue-router';

// types
type Breadcrumb = {
  label: string;
  to?: RouteLocationRaw;
};

// props
const props = defineProps<{
  title: string;
  breadcrumbs: Breadcrumb[];
  context?: string;
}>();

// selectors
const backLink = computed(() => {
  // "Volver" always goes to the parent: the breadcrumb before the current page
  const parent = props.breadcrumbs[props.breadcrumbs.length - 2];
  return parent?.to ? parent : null;
});
</script>

<template>
  <header class="mb-4">
    <nav aria-label="Ruta de navegación">
      <ol class="breadcrumb small mb-2">
        <li
          v-for="(breadcrumb, index) in props.breadcrumbs"
          :key="`${index}-${breadcrumb.label}`"
          class="breadcrumb-item"
          :class="{ active: index === props.breadcrumbs.length - 1 }"
          :aria-current="index === props.breadcrumbs.length - 1 ? 'page' : undefined"
        >
          <RouterLink
            v-if="breadcrumb.to && index < props.breadcrumbs.length - 1"
            :to="breadcrumb.to"
            class="app-link text-secondary"
          >
            {{ breadcrumb.label }}
          </RouterLink>
          <template v-else>{{ breadcrumb.label }}</template>
        </li>
      </ol>
    </nav>

    <RouterLink
      v-if="backLink?.to"
      :to="backLink.to"
      class="back-link d-inline-flex align-items-center gap-2 small fw-semibold text-secondary text-decoration-none mb-2"
    >
      <i class="fas fa-arrow-left" aria-hidden="true"></i>
      Volver a {{ backLink.label }}
    </RouterLink>

    <div class="d-flex flex-column flex-md-row align-items-md-center justify-content-between gap-3">
      <div class="title-block">
        <h1 class="display-6 fw-bold text-body text-truncate mb-0" :title="props.title">
          {{ props.title }}
        </h1>
        <p v-if="props.context" class="text-secondary mb-0 mt-1">{{ props.context }}</p>
      </div>
      <div v-if="$slots.actions" class="d-flex flex-wrap gap-2 flex-shrink-0">
        <slot name="actions"></slot>
      </div>
    </div>
  </header>
</template>

<style scoped>
.title-block {
  min-width: 0;
}

.back-link:hover,
.back-link:focus-visible {
  color: var(--bs-body-color) !important;
}
</style>
