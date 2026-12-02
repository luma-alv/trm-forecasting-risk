<script setup lang="ts">
// external libraries imports
import { BarController, BarElement, CategoryScale, Chart, LinearScale, Tooltip } from 'chart.js';
import { onMounted, onUnmounted, ref, watch } from 'vue';

// internal application code imports
import type SettlementInterface from '@/features/forecast/interfaces/SettlementInterface.js';
import ForecastChartUtil, {
  COLOR_DOWN,
  COLOR_DOWN_FILL,
  COLOR_UP,
  COLOR_UP_FILL,
  type Range,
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
let chart: Chart<'bar', Range[], string> | null = null;

// constants
const GAIN_DATASET = 0;
const LOSS_DATASET = 1;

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
  // day 1 is the reference, so its bar is empty; the chart starts at day 2
  const days = props.settlement.days.filter((day) => day.horizon > 1);
  const ranges = days.map((day): [number, number] => [day.gain_low_cop, day.gain_high_cop]);
  const barStyle = { borderWidth: 1.5, borderSkipped: false, maxBarThickness: 36, grouped: false };
  chart = new Chart(canvasRef.value, {
    type: 'bar',
    data: {
      labels: days.map((day) => `Día ${day.horizon} · ${DateFormatUtil.formatDay(day.date)}`),
      datasets: [
        {
          // 9 of 10 scenarios fall inside each bar: green where the client gains, red where it loses
          data: ranges.map((range) => ForecastChartUtil.above(range, 0)),
          backgroundColor: COLOR_UP_FILL,
          borderColor: COLOR_UP,
          ...barStyle,
        },
        {
          data: ranges.map((range) => ForecastChartUtil.below(range, 0)),
          backgroundColor: COLOR_DOWN_FILL,
          borderColor: COLOR_DOWN,
          ...barStyle,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          filter: (item) =>
            item.datasetIndex === GAIN_DATASET ||
            (item.datasetIndex === LOSS_DATASET &&
              chart?.data.datasets[GAIN_DATASET]?.data[item.dataIndex] === null),
          callbacks: {
            label: (item) => {
              const day = days[item.dataIndex];
              if (!day) {
                return '';
              }
              return [
                `Ganas en ${NumberFormatUtil.formatProbability(day.p_gain)} de los escenarios`,
                `Mejor caso: ${NumberFormatUtil.formatCop(day.gain_high_cop)}`,
                `Peor caso: ${NumberFormatUtil.formatCop(day.gain_low_cop)}`,
              ];
            },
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
          ticks: { callback: (value) => NumberFormatUtil.formatCopMillions(Number(value)) },
        },
      },
    },
    plugins: [
      ForecastChartUtil.referenceLine<'bar'>('zero', 0, 'Igual que el día 1'),
      ForecastChartUtil.markers(
        'expected',
        days.map((day) => day.expected_gain_cop),
      ),
    ],
  });
}
</script>

<template>
  <div class="chart-box">
    <canvas
      ref="canvasRef"
      role="img"
      aria-label="Cuánto podrías ganar o perder en pesos si liquidas cada día en vez del día 1"
    ></canvas>
  </div>
</template>
