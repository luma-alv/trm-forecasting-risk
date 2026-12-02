<script setup lang="ts">
// external libraries imports
import { BarController, BarElement, CategoryScale, Chart, LinearScale, Tooltip } from 'chart.js';
import { onMounted, onUnmounted, ref, watch } from 'vue';

// internal application code imports
import type TargetInterface from '@/features/forecast/interfaces/TargetInterface.js';
import ForecastChartUtil, {
  COLOR_UP,
  COLOR_UP_FILL,
} from '@/features/forecast/utils/ForecastChartUtil.js';
import DateFormatUtil from '@/shared/utils/DateFormatUtil.js';
import NumberFormatUtil from '@/shared/utils/NumberFormatUtil.js';

Chart.register(BarController, BarElement, CategoryScale, LinearScale, Tooltip);

// types
type Props = {
  target: TargetInterface;
};

// props
const props = defineProps<Props>();

// reactive variables
const canvasRef = ref<HTMLCanvasElement | null>(null);
let chart: Chart<'bar', number[], string> | null = null;

// watchers
watch(
  () => props.target,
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
  const days = props.target.days;
  chart = new Chart(canvasRef.value, {
    type: 'bar',
    data: {
      labels: days.map((day) => `Día ${day.horizon} · ${DateFormatUtil.formatDay(day.date)}`),
      datasets: [
        {
          // cumulative: the chance that the order has been filled by the end of each day
          data: days.map((day) => day.p_reached_by),
          backgroundColor: COLOR_UP_FILL,
          borderColor: COLOR_UP,
          borderWidth: 1.5,
          borderRadius: 6,
          maxBarThickness: 36,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (item) =>
              `${NumberFormatUtil.formatProbability(Number(item.raw))} de probabilidad de haberse ejecutado`,
          },
        },
      },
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
        y: {
          beginAtZero: true,
          max: 1,
          ticks: { callback: (value) => NumberFormatUtil.formatProbability(Number(value)) },
        },
      },
    },
  });
}
</script>

<template>
  <div class="chart-box">
    <canvas
      ref="canvasRef"
      role="img"
      aria-label="Probabilidad acumulada de que el precio objetivo se alcance cada día"
    ></canvas>
  </div>
</template>
