<script setup lang="ts">
// external libraries imports
import {
  CategoryScale,
  Chart,
  LinearScale,
  LineController,
  LineElement,
  PointElement,
} from 'chart.js';
import { onMounted, onUnmounted, ref, watch } from 'vue';

// internal application code imports
import type { ForecastDay } from '@/features/forecast/interfaces/ForecastInterface.js';
import ForecastChartUtil, {
  COLOR_DOWN_LINE,
  COLOR_UP_LINE,
} from '@/features/forecast/utils/ForecastChartUtil.js';
import DateFormatUtil from '@/shared/utils/DateFormatUtil.js';
import NumberFormatUtil from '@/shared/utils/NumberFormatUtil.js';

Chart.register(CategoryScale, LinearScale, LineController, LineElement, PointElement);

// types
type Props = {
  paths: number[][];
  days: ForecastDay[];
  origin: number;
};

// props
const props = defineProps<Props>();

// reactive variables
const canvasRef = ref<HTMLCanvasElement | null>(null);
let chart: Chart<'line', number[], string> | null = null;

// watchers
watch(
  () => [props.paths, props.days],
  () => draw(),
);

// on mounted
onMounted(() => draw());

onUnmounted(() => chart?.destroy());

// functions
function draw() {
  chart?.destroy();
  if (!canvasRef.value) {
    return;
  }
  const window = props.days.length;
  chart = new Chart(canvasRef.value, {
    type: 'line',
    data: {
      labels: [
        'Hoy',
        ...props.days.map((day) => `Día ${day.horizon} · ${DateFormatUtil.formatDay(day.date)}`),
      ],
      // every path starts at today's TRM; its color says where it ends inside the window
      datasets: props.paths.map((path) => {
        const visible = path.slice(0, window);
        const ends = visible[visible.length - 1] ?? props.origin;
        return {
          data: [props.origin, ...visible],
          borderColor: ends > props.origin ? COLOR_UP_LINE : COLOR_DOWN_LINE,
          borderWidth: 1.5,
          pointRadius: 0,
          tension: 0.25,
        };
      }),
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      events: [],
      plugins: { legend: { display: false }, tooltip: { enabled: false } },
      scales: {
        x: {
          grid: { display: false },
          ticks: {
            maxRotation: 0,
            autoSkip: true,
            callback(value) {
              return ForecastChartUtil.shortDayTick(this.getLabelForValue(Number(value)));
            },
          },
        },
        y: { ticks: { callback: (value) => NumberFormatUtil.formatNumber(Number(value), 0) } },
      },
    },
    plugins: [ForecastChartUtil.referenceLine<'line'>('today', props.origin, 'TRM vigente')],
  });
}
</script>

<template>
  <div class="chart-box">
    <canvas
      ref="canvasRef"
      role="img"
      aria-label="Escenarios simulados de la TRM: verdes si el dólar termina más caro, rojos si termina más barato"
    ></canvas>
  </div>
</template>
