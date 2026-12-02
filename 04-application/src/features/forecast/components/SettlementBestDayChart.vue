<script setup lang="ts">
// external libraries imports
import { BarController, BarElement, CategoryScale, Chart, LinearScale, Tooltip } from 'chart.js';
import { onMounted, onUnmounted, ref, watch } from 'vue';

// internal application code imports
import type SettlementInterface from '@/features/forecast/interfaces/SettlementInterface.js';
import ForecastChartUtil, {
  COLOR_LIGHT,
  COLOR_UP,
} from '@/features/forecast/utils/ForecastChartUtil.js';
import DateFormatUtil from '@/shared/utils/DateFormatUtil.js';
import NumberFormatUtil from '@/shared/utils/NumberFormatUtil.js';

Chart.register(BarController, BarElement, CategoryScale, LinearScale, Tooltip);

// types
type Props = {
  settlement: SettlementInterface;
};

// props
const props = defineProps<Props>();

// reactive variables
const canvasRef = ref<HTMLCanvasElement | null>(null);
let chart: Chart<'bar', number[], string> | null = null;

// watchers
watch(
  () => props.settlement,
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
  const days = props.settlement.days;
  chart = new Chart(canvasRef.value, {
    type: 'bar',
    data: {
      labels: days.map((day) => `Día ${day.horizon} · ${DateFormatUtil.formatDay(day.date)}`),
      datasets: [
        {
          data: days.map((day) => day.p_best),
          // the recommended day stands out
          backgroundColor: days.map((day) =>
            day.horizon === props.settlement.recommended_horizon ? COLOR_UP : COLOR_LIGHT,
          ),
          maxBarThickness: 36,
          borderRadius: 6,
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
              `${NumberFormatUtil.formatProbability(Number(item.raw))} de probabilidad de ser el mejor día`,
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
      aria-label="Probabilidad de que cada día sea el mejor para liquidar"
    ></canvas>
  </div>
</template>
