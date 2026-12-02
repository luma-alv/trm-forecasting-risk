<script setup lang="ts">
// external libraries imports
import { computed } from 'vue';

// internal application code imports
import { getStrategyLabel } from '@/features/forecast/enums/strategyEnum.js';
import type { SettlementStrategy } from '@/features/forecast/interfaces/SettlementInterface.js';
import type TargetInterface from '@/features/forecast/interfaces/TargetInterface.js';
import NumberFormatUtil from '@/shared/utils/NumberFormatUtil.js';

// types
type Props = {
  strategies: SettlementStrategy[];
  target?: TargetInterface | null;
};

type Row = {
  key: string;
  label: string;
  detail: string;
  expected: number;
  low: number;
  high: number;
  pGain: number;
};

// props
const props = withDefaults(defineProps<Props>(), {
  target: null,
});

// constants
// a range narrower than this share of the scale is drawn as a dot (a fixed result)
const MIN_VISIBLE_WIDTH = 1.5;

// selectors
const rows = computed<Row[]>(() => {
  const rows: Row[] = props.strategies.map((strategy) => ({
    key: strategy.key,
    label: getStrategyLabel(strategy.key),
    detail: detailOf(strategy),
    expected: strategy.expected_gain_cop,
    low: strategy.gain_low_cop,
    high: strategy.gain_high_cop,
    pGain: strategy.p_gain,
  }));
  if (props.target) {
    rows.push({
      key: 'target',
      label: getStrategyLabel('target'),
      detail: `A $ ${NumberFormatUtil.formatNumber(props.target.target_trm, 0)}: se ejecuta en ${NumberFormatUtil.formatProbability(props.target.p_reach)}`,
      expected: props.target.expected_gain_cop,
      low: props.target.gain_low_cop,
      high: props.target.gain_high_cop,
      pGain: props.target.p_gain,
    });
  }
  return rows;
});

// the same scale for every row, symmetric around zero (today's TRM)
const scale = computed(() =>
  Math.max(1, ...rows.value.flatMap((row) => [Math.abs(row.low), Math.abs(row.high)])),
);

// the row whose worst case hurts least
const safestKey = computed(() => {
  const [first, ...rest] = rows.value;
  return first ? rest.reduce((best, row) => (row.low > best.low ? row : best), first).key : '';
});

// functions
function detailOf(strategy: SettlementStrategy): string {
  if (strategy.key === 'day_1') {
    return 'Todo el monto el próximo día hábil';
  }
  if (strategy.key === 'split') {
    return `Partes iguales durante ${strategy.horizon} días hábiles`;
  }
  if (strategy.key === 'wait') {
    return `Todo el monto el día ${strategy.horizon}`;
  }
  return `Fijas hoy el precio del día ${strategy.horizon} (indicativo)`;
}

// horizontal position (0-100 %) of a COP value on the shared scale
function position(value: number): number {
  return 50 + (value / scale.value) * 50;
}

function negativePart(row: Row): { left: string; width: string } | null {
  if (row.low >= 0) {
    return null;
  }
  const start = position(row.low);
  return { left: `${start}%`, width: `${position(Math.min(row.high, 0)) - start}%` };
}

function positivePart(row: Row): { left: string; width: string } | null {
  if (row.high <= 0) {
    return null;
  }
  const start = position(Math.max(row.low, 0));
  return { left: `${start}%`, width: `${position(row.high) - start}%` };
}

function isFixed(row: Row): boolean {
  return position(row.high) - position(row.low) < MIN_VISIBLE_WIDTH;
}
</script>

<template>
  <ul class="list-unstyled mb-0 d-grid gap-3">
    <li v-for="row in rows" :key="row.key">
      <div class="d-flex justify-content-between align-items-baseline gap-2">
        <p class="fw-semibold mb-0">
          {{ row.label }}
          <span v-if="row.key === safestKey" class="badge rounded-pill strategy-badge ms-1">
            Menor riesgo
          </span>
        </p>
        <p class="fw-bold mb-0 text-nowrap" :class="row.expected >= 0 ? 'text-up' : 'text-down'">
          {{ NumberFormatUtil.formatSignedCopCompact(row.expected) }}
        </p>
      </div>
      <p class="small text-secondary mb-1">{{ row.detail }}</p>
      <div
        class="strategy-range"
        role="img"
        :aria-label="`${row.label}: esperado ${NumberFormatUtil.formatSignedCopCompact(row.expected)}, ganas en ${NumberFormatUtil.formatProbability(row.pGain)}, peor caso ${NumberFormatUtil.formatSignedCopCompact(row.low)}, mejor caso ${NumberFormatUtil.formatSignedCopCompact(row.high)}`"
      >
        <span class="strategy-zero"></span>
        <template v-if="isFixed(row)">
          <span
            class="strategy-dot"
            :class="row.expected >= 0 ? 'bg-up' : 'bg-down'"
            :style="{ left: `${position(row.expected)}%` }"
          ></span>
        </template>
        <template v-else>
          <span
            v-if="negativePart(row)"
            class="strategy-bar bg-down"
            :style="negativePart(row) ?? {}"
          ></span>
          <span
            v-if="positivePart(row)"
            class="strategy-bar bg-up"
            :style="positivePart(row) ?? {}"
          ></span>
          <span class="strategy-mark" :style="{ left: `${position(row.expected)}%` }"></span>
        </template>
      </div>
      <div class="d-flex justify-content-between small text-secondary mt-1">
        <span>Peor: {{ NumberFormatUtil.formatSignedCopCompact(row.low) }}</span>
        <span v-if="isFixed(row)">Resultado fijo</span>
        <span v-else>Ganas en {{ NumberFormatUtil.formatProbability(row.pGain) }}</span>
        <span>Mejor: {{ NumberFormatUtil.formatSignedCopCompact(row.high) }}</span>
      </div>
    </li>
  </ul>
</template>
