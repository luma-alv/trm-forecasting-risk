<script setup lang="ts">
// external libraries imports
import {
  BarController,
  BarElement,
  CategoryScale,
  Chart,
  LinearScale,
  Tooltip,
  type Plugin,
} from 'chart.js';
import { onMounted, onUnmounted, ref, watch } from 'vue';

// internal application code imports
import ForecastChartUtil, {
  COLOR_DOWN,
  COLOR_DOWN_FILL,
  COLOR_UP,
  COLOR_UP_FILL,
  type Candle,
  type Range,
} from '@/features/forecast/utils/ForecastChartUtil.js';
import NumberFormatUtil from '@/shared/utils/NumberFormatUtil.js';

Chart.register(BarController, BarElement, CategoryScale, LinearScale, Tooltip);

// types
type Props = {
  candles: Candle[];
  reference?: number | null;
  referenceLabel?: string;
  // one dark dot per candle (e.g. the indicative forward of each day)
  markers?: number[] | null;
  description: string;
};

// props
const props = withDefaults(defineProps<Props>(), {
  reference: null,
  referenceLabel: '',
  markers: null,
});

// reactive variables
const canvasRef = ref<HTMLCanvasElement | null>(null);
let chart: Chart<'bar', Range[], string> | null = null;

// constants
const UP_BODY_DATASET = 2;
const DOWN_BODY_DATASET = 3;

// watchers
watch(
  () => [props.candles, props.reference, props.markers],
  () => draw(),
);

// on mounted
onMounted(() => draw());

onUnmounted(() => chart?.destroy());

// functions
function upPart(candle: Candle, range: [number, number]): Range {
  // a past week is all green or all red; a forecast day is green above today's TRM
  if (candle.rising !== null) {
    return candle.rising ? range : null;
  }
  return props.reference === null ? range : ForecastChartUtil.above(range, props.reference);
}

function downPart(candle: Candle, range: [number, number]): Range {
  if (candle.rising !== null) {
    return candle.rising ? null : range;
  }
  return props.reference === null ? null : ForecastChartUtil.below(range, props.reference);
}

function draw() {
  chart?.destroy();
  if (!canvasRef.value) {
    return;
  }
  const plugins: Plugin<'bar'>[] = [];
  if (props.reference !== null) {
    plugins.push(
      ForecastChartUtil.referenceLine<'bar'>('reference', props.reference, props.referenceLabel),
    );
  }
  if (props.markers) {
    plugins.push(ForecastChartUtil.markers('markers', props.markers));
  }
  const wick = (candle: Candle): [number, number] => [candle.low, candle.high];
  const body = (candle: Candle): [number, number] => [candle.bodyLow, candle.bodyHigh];
  const wickStyle = { barThickness: 2, grouped: false };
  const bodyStyle = { borderWidth: 1.5, borderSkipped: false, maxBarThickness: 28, grouped: false };
  chart = new Chart(canvasRef.value, {
    type: 'bar',
    data: {
      labels: props.candles.map((candle) => candle.label),
      datasets: [
        {
          data: props.candles.map((candle) => upPart(candle, wick(candle))),
          backgroundColor: COLOR_UP,
          ...wickStyle,
        },
        {
          data: props.candles.map((candle) => downPart(candle, wick(candle))),
          backgroundColor: COLOR_DOWN,
          ...wickStyle,
        },
        {
          data: props.candles.map((candle) => upPart(candle, body(candle))),
          backgroundColor: COLOR_UP_FILL,
          borderColor: COLOR_UP,
          ...bodyStyle,
        },
        {
          data: props.candles.map((candle) => downPart(candle, body(candle))),
          backgroundColor: COLOR_DOWN_FILL,
          borderColor: COLOR_DOWN,
          ...bodyStyle,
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
          // one tooltip per candle: the green body, or the red one when there is no green part
          filter: (item) =>
            item.datasetIndex === UP_BODY_DATASET ||
            (item.datasetIndex === DOWN_BODY_DATASET &&
              chart?.data.datasets[UP_BODY_DATASET]?.data[item.dataIndex] === null),
          callbacks: {
            label: (item) => props.candles[item.dataIndex]?.details ?? [],
          },
        },
      },
      scales: {
        x: { grid: { display: false }, ticks: { maxRotation: 45, autoSkip: true } },
        y: {
          // floating bars: the axis must not start at zero or the candles flatten
          beginAtZero: false,
          ticks: { callback: (value) => NumberFormatUtil.formatNumber(Number(value), 0) },
        },
      },
    },
    plugins,
  });
}
</script>

<template>
  <div class="chart-box">
    <canvas ref="canvasRef" role="img" :aria-label="props.description"></canvas>
  </div>
</template>
