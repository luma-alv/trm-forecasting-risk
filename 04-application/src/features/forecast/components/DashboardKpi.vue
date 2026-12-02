<script setup lang="ts">
// types
type Tone = 'up' | 'down' | 'alert' | 'brand' | 'neutral';

type Props = {
  label: string;
  value: string;
  note?: string;
  icon: string;
  tone?: Tone;
};

// props
const props = withDefaults(defineProps<Props>(), {
  note: '',
  tone: 'neutral',
});
</script>

<template>
  <div class="app-card h-100 kpi-card" :class="`kpi-${props.tone}`">
    <div class="card-body p-3">
      <div class="d-flex align-items-center gap-2 mb-2">
        <span class="kpi-icon d-flex align-items-center justify-content-center" aria-hidden="true">
          <i class="fas" :class="props.icon"></i>
        </span>
        <p class="stat-label mb-0">{{ props.label }}</p>
      </div>
      <p class="kpi-value mb-0">{{ props.value }}</p>
      <p v-if="props.note" class="small text-secondary mb-0">{{ props.note }}</p>
    </div>
  </div>
</template>
