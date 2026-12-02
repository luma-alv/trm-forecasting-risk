<script setup lang="ts">
// external libraries imports
import { computed, onMounted, ref } from 'vue';

// internal application code imports
import DashboardKpi from '@/features/forecast/components/DashboardKpi.vue';
import ForecastCandleChart from '@/features/forecast/components/ForecastCandleChart.vue';
import ForecastScenarioChart from '@/features/forecast/components/ForecastScenarioChart.vue';
import SettlementBestDayChart from '@/features/forecast/components/SettlementBestDayChart.vue';
import SettlementGainChart from '@/features/forecast/components/SettlementGainChart.vue';
import SettlementStrategyList from '@/features/forecast/components/SettlementStrategyList.vue';
import TargetReachChart from '@/features/forecast/components/TargetReachChart.vue';
import {
  OPERATION_ENUM_OPTIONS,
  OPERATION_SHORT_ENUM,
} from '@/features/forecast/enums/operationEnum.js';
import type ForecastInterface from '@/features/forecast/interfaces/ForecastInterface.js';
import type SettlementInterface from '@/features/forecast/interfaces/SettlementInterface.js';
import type { SettlementRequest } from '@/features/forecast/interfaces/SettlementInterface.js';
import type TargetInterface from '@/features/forecast/interfaces/TargetInterface.js';
import ForecastService from '@/features/forecast/services/ForecastService.js';
import ForecastChartUtil from '@/features/forecast/utils/ForecastChartUtil.js';
import ForecastInsightUtil from '@/features/forecast/utils/ForecastInsightUtil.js';
import PageHeader from '@/shared/components/PageHeader.vue';
import DateFormatUtil from '@/shared/utils/DateFormatUtil.js';
import NumberFormatUtil from '@/shared/utils/NumberFormatUtil.js';

// reactive variables
const loading = ref(true);
const calculating = ref(false);
const loadErrorMessage = ref('');
const actionErrorMessage = ref('');
const forecast = ref<ForecastInterface | null>(null);
const settlement = ref<SettlementInterface | null>(null);
const form = ref<SettlementRequest>({ operation: 'import', usd_amount: 100000, window_days: 10 });
const target = ref<TargetInterface | null>(null);
const targetTrm = ref<number | null>(null);
const targetCalculating = ref(false);
const targetErrorMessage = ref('');

// constants
const HISTORY_WEEKS = 20;
const MAX_USD_AMOUNT = 100_000_000;
const WINDOW_OPTIONS = Array.from({ length: 10 }, (_, index) => index + 1);
const BREADCRUMBS = [{ label: 'Inicio', to: { name: 'home' } }, { label: 'Planear operación' }];
// a day that is the best in at least half of the scenarios stands out
const LIKELY_BEST_DAY = 0.5;
// between these shares of scenarios going up, up and down are about as likely
const EVEN_ODDS_LOW = 0.45;
const EVEN_ODDS_HIGH = 0.55;
// the suggested price target: this share better than today's TRM, rounded to whole tens
const DEFAULT_TARGET_PCT = 1.5;
const TARGET_ROUNDING = 10;
// a volatility above this percentile of history is flagged
const HIGH_VOLATILITY_PERCENTILE = 80;

// selectors
const context = computed(() => {
  if (!forecast.value) {
    return '';
  }
  const origin = DateFormatUtil.formatDate(forecast.value.origin);
  const trm = NumberFormatUtil.formatTrm(forecast.value.origin_trm);
  const updated = DateFormatUtil.formatDateTime(forecast.value.generated_at);
  return `TRM vigente el ${origin}: $ ${trm} · actualizado el ${updated}`;
});

const isImport = computed(() => settlement.value?.operation === 'import');

const recommendedDay = computed(() =>
  settlement.value?.days.find((day) => day.horizon === settlement.value?.recommended_horizon),
);

const lastDay = computed(() => settlement.value?.days[settlement.value.days.length - 1]);

const forwardMarkers = computed(() => {
  const levels = forecast.value?.forward.levels;
  if (forecast.value?.forward.status !== 'ok' || !levels) {
    return null;
  }
  return levels.slice(0, windowForecastDays.value.length);
});

const targetTitle = computed(() => {
  const plan = target.value;
  if (!plan) {
    return '';
  }
  return `Tu orden a $ ${NumberFormatUtil.formatNumber(plan.target_trm, 2)} se ejecuta en ${NumberFormatUtil.formatProbability(plan.p_reach)} de los escenarios`;
});

const windowForecastDays = computed(() => {
  if (!forecast.value) {
    return [];
  }
  return forecast.value.days.slice(0, settlement.value?.window_days ?? forecast.value.days.length);
});

const lastForecastDay = computed(
  () => windowForecastDays.value[windowForecastDays.value.length - 1],
);

const forecastCandles = computed(() => ForecastChartUtil.forecastCandles(windowForecastDays.value));

const historyCandles = computed(() =>
  forecast.value ? ForecastChartUtil.historyCandles(forecast.value.history, HISTORY_WEEKS) : [],
);

const insights = computed(() =>
  forecast.value
    ? [
        ...ForecastInsightUtil.trmInsights(forecast.value.trm_summary),
        ...ForecastInsightUtil.driverInsights(forecast.value.drivers),
      ]
    : [],
);

const moveTitle = computed(() => {
  const day = lastForecastDay.value;
  if (!forecast.value || !day) {
    return '';
  }
  const origin = forecast.value.origin_trm;
  const move = Math.max(day.q95 - origin, origin - day.q05);
  return `El dólar puede moverse hasta ±$ ${NumberFormatUtil.formatNumber(move, 0)} en ${day.horizon} ${day.horizon === 1 ? 'día hábil' : 'días hábiles'}`;
});

const scenarioTitle = computed(() => {
  const pUp = lastForecastDay.value?.p_up ?? 0.5;
  if (pUp >= EVEN_ODDS_LOW && pUp <= EVEN_ODDS_HIGH) {
    return 'Subir o bajar: el dólar tiene las mismas opciones';
  }
  return pUp > EVEN_ODDS_HIGH
    ? 'El dólar tiene más opciones de subir'
    : 'El dólar tiene más opciones de bajar';
});

const recommendationLine = computed(() => {
  const plan = settlement.value;
  const day = recommendedDay.value;
  if (!plan || !day) {
    return '';
  }
  if (plan.recommended_horizon === 1 && plan.max_expected_gain_cop <= 0) {
    return 'Cualquier otro día te deja en promedio igual o peor y sí aumenta tu riesgo.';
  }
  if (plan.recommended_horizon === 1) {
    return `Esperar no mejora tu precio esperado (${NumberFormatUtil.formatCop(plan.max_expected_gain_cop)} como máximo) y sí aumenta tu riesgo.`;
  }
  return `Esperar al día ${day.horizon} te deja en promedio ${NumberFormatUtil.formatCop(day.expected_gain_cop)} más; ganas en ${NumberFormatUtil.formatProbability(day.p_gain)} de los escenarios.`;
});

const rangeKpi = computed(() => {
  const day = lastForecastDay.value;
  return day
    ? `${NumberFormatUtil.formatNumber(day.q05, 0)} – ${NumberFormatUtil.formatNumber(day.q95, 0)}`
    : '—';
});

const forwardKpi = computed(() => {
  const day = lastDay.value;
  return day && day.forward_trm !== null
    ? `$ ${NumberFormatUtil.formatTrm(day.forward_trm)}`
    : 'Sin dato';
});

const forwardNote = computed(() => {
  const info = forecast.value?.forward;
  if (info?.status !== 'ok') {
    return 'Hoy faltan las tasas de interés';
  }
  return `IBR ${NumberFormatUtil.formatPercent(info.cop_rate_pct ?? 0)} vs. Fed ${NumberFormatUtil.formatPercent(info.usd_rate_pct ?? 0)}`;
});

const volatilityHigh = computed(
  () => (forecast.value?.trm_summary.volatility_percentile ?? 0) >= HIGH_VOLATILITY_PERCENTILE,
);

const windowLabel = computed(() => {
  const days = lastForecastDay.value?.horizon ?? 0;
  return days === 1 ? '1 día hábil' : `${days} días hábiles`;
});

const bestDayTitle = computed(() => {
  const days = settlement.value?.days ?? [];
  if (days.length < 2) {
    return 'Liquida el día 1: es tu única opción';
  }
  const top = days.reduce((best, day) => (day.p_best > best.p_best ? day : best));
  // a day that is the best in most scenarios is worth naming; otherwise none is a safe bet
  if (top.p_best >= LIKELY_BEST_DAY) {
    return `El día ${top.horizon} es tu mejor opción en ${NumberFormatUtil.formatProbability(top.p_best)} de los escenarios`;
  }
  return `Ningún día es seguro: el más probable apenas llega a ${NumberFormatUtil.formatProbability(top.p_best)}`;
});

const gainTitle = computed(() => {
  const plan = settlement.value;
  const day = recommendedDay.value;
  const last = lastDay.value;
  if (!plan || !day || !last) {
    return '';
  }
  if (plan.recommended_horizon === 1) {
    return `Esperar no te da ventaja: puedes ganar o perder hasta ${NumberFormatUtil.formatCopMillions(Math.max(last.gain_high_cop, -last.gain_low_cop))}`;
  }
  return `Esperar al día ${day.horizon} te deja en promedio ${NumberFormatUtil.formatCop(day.expected_gain_cop)} más`;
});

const historyChange = computed(() => {
  const history = forecast.value?.history ?? [];
  const weeks = [...new Set(history.map((point) => DateFormatUtil.weekStart(point.date)))];
  const firstWeek = weeks[Math.max(weeks.length - HISTORY_WEEKS, 0)];
  const first = history.find((point) => DateFormatUtil.weekStart(point.date) === firstWeek);
  const last = history[history.length - 1];
  return first && last ? (last.trm / first.trm - 1) * 100 : 0;
});

const historyTitle = computed(
  () =>
    `El dólar ${historyChange.value >= 0 ? 'subió' : 'bajó'} ${NumberFormatUtil.formatPercent(Math.abs(historyChange.value))} en las últimas ${HISTORY_WEEKS} semanas`,
);

// on mounted
onMounted(async () => {
  try {
    forecast.value = await ForecastService.getLatest();
  } catch (error: unknown) {
    loadErrorMessage.value = ForecastService.getApiErrorMessage(
      error,
      'No pudimos cargar el pronóstico.',
    );
  } finally {
    loading.value = false;
  }
  if (forecast.value) {
    await calculate();
  }
});

// functions
async function calculate() {
  calculating.value = true;
  actionErrorMessage.value = '';
  try {
    settlement.value = await ForecastService.getSettlement(form.value);
  } catch (error: unknown) {
    actionErrorMessage.value = ForecastService.getApiErrorMessage(
      error,
      'No pudimos calcular tu operación. Verifica los datos.',
    );
    window.scrollTo({ top: 0, behavior: 'smooth' });
    return;
  } finally {
    calculating.value = false;
  }
  // a new operation needs a target on its own side of today's TRM
  if (targetTrm.value === null || target.value?.operation !== form.value.operation) {
    targetTrm.value = defaultTarget();
  }
  await calculateTarget();
}

function defaultTarget(): number | null {
  if (!forecast.value) {
    return null;
  }
  const direction = form.value.operation === 'export' ? 1 : -1;
  const level = forecast.value.origin_trm * (1 + (direction * DEFAULT_TARGET_PCT) / 100);
  return Math.round(level / TARGET_ROUNDING) * TARGET_ROUNDING;
}

async function calculateTarget() {
  targetCalculating.value = true;
  targetErrorMessage.value = '';
  try {
    target.value = await ForecastService.getTarget({
      operation: form.value.operation,
      usd_amount: form.value.usd_amount,
      target_trm: targetTrm.value,
      window_days: form.value.window_days,
    });
  } catch (error: unknown) {
    target.value = null;
    targetErrorMessage.value = ForecastService.getApiErrorMessage(
      error,
      'No pudimos calcular tu precio objetivo. Verifica el valor.',
    );
  } finally {
    targetCalculating.value = false;
  }
}

function pUpOf(horizon: number): number {
  return forecast.value?.days.find((day) => day.horizon === horizon)?.p_up ?? 0;
}
</script>

<template>
  <div class="px-3 px-md-4 pt-3 pb-5 dashboard">
    <PageHeader title="Planear operación" :breadcrumbs="BREADCRUMBS" :context="context" />

    <div v-if="loading" class="app-card">
      <div class="card-body p-4 text-secondary">Cargando…</div>
    </div>

    <div v-else-if="loadErrorMessage" class="app-card">
      <div class="card-body p-4 text-danger">{{ loadErrorMessage }}</div>
    </div>

    <div v-else-if="forecast" class="d-flex flex-column gap-3">
      <div
        v-if="actionErrorMessage"
        class="alert alert-danger border-0 shadow-sm mb-0"
        role="alert"
      >
        {{ actionErrorMessage }}
      </div>

      <!-- the client's operation: one compact toolbar -->
      <form class="app-card" @submit.prevent="calculate">
        <div class="card-body px-3 py-3">
          <div class="row g-2 align-items-end">
            <div class="col-md-4">
              <span id="operation-label" class="form-label small fw-semibold d-block mb-1">
                Tu operación <span class="required-mark" aria-hidden="true">*</span>
              </span>
              <div class="btn-group w-100" role="group" aria-labelledby="operation-label">
                <template v-for="option in OPERATION_ENUM_OPTIONS" :key="option.value">
                  <input
                    :id="`operation-${option.value}`"
                    v-model="form.operation"
                    type="radio"
                    class="btn-check"
                    name="operation"
                    :value="option.value"
                    required
                  />
                  <label
                    class="btn btn-outline-brand rounded-3 small"
                    :for="`operation-${option.value}`"
                  >
                    {{ OPERATION_SHORT_ENUM[option.value] }}
                  </label>
                </template>
              </div>
            </div>
            <div class="col-6 col-md-3">
              <label class="form-label small fw-semibold mb-1" for="usd_amount">
                Monto (USD) <span class="required-mark" aria-hidden="true">*</span>
              </label>
              <input
                id="usd_amount"
                v-model.number="form.usd_amount"
                type="number"
                min="1"
                :max="MAX_USD_AMOUNT"
                step="1"
                class="form-control rounded-3"
                required
              />
            </div>
            <div class="col-6 col-md-3">
              <label class="form-label small fw-semibold mb-1" for="window_days">
                Puedes liquidar en <span class="required-mark" aria-hidden="true">*</span>
              </label>
              <select
                id="window_days"
                v-model.number="form.window_days"
                class="form-select rounded-3"
                required
              >
                <option v-for="days in WINDOW_OPTIONS" :key="days" :value="days">
                  {{ days === 1 ? '1 día hábil' : `${days} días hábiles` }}
                </option>
              </select>
            </div>
            <div class="col-md-2 d-grid">
              <button
                type="submit"
                class="btn btn-brand rounded-3 d-inline-flex align-items-center justify-content-center gap-2"
                :disabled="calculating"
              >
                <i class="fas fa-calculator" aria-hidden="true"></i>
                {{ calculating ? 'Calculando…' : 'Calcular' }}
              </button>
            </div>
          </div>
        </div>
      </form>

      <!-- key figures -->
      <div class="row g-3 row-cols-2 row-cols-lg-3 row-cols-xl-5">
        <div class="col">
          <DashboardKpi
            label="TRM hoy"
            icon="fa-dollar-sign"
            :value="`$ ${NumberFormatUtil.formatTrm(forecast.origin_trm)}`"
            :note="`${forecast.trm_summary.change_pct >= 0 ? '+' : '−'}${NumberFormatUtil.formatPercent(Math.abs(forecast.trm_summary.change_pct))} en 2 semanas`"
            :tone="forecast.trm_summary.change_pct >= 0 ? 'up' : 'down'"
          />
        </div>
        <div class="col">
          <DashboardKpi
            :label="`Rango a ${windowLabel}`"
            icon="fa-arrows-up-down"
            :value="rangeKpi"
            note="9 de 10 escenarios"
          />
        </div>
        <div class="col">
          <DashboardKpi
            :label="`Forward a ${windowLabel}`"
            icon="fa-lock"
            :value="forwardKpi"
            :note="forwardNote"
            tone="brand"
          />
        </div>
        <div class="col">
          <DashboardKpi
            label="Volatilidad"
            icon="fa-wave-square"
            :value="`${NumberFormatUtil.formatPercent(forecast.trm_summary.volatility_annual_pct)} anual`"
            :note="`Mayor que el ${NumberFormatUtil.formatNumber(forecast.trm_summary.volatility_percentile, 0)} % de los días`"
            :tone="volatilityHigh ? 'alert' : 'neutral'"
          />
        </div>
        <div class="col-12 col-lg">
          <DashboardKpi
            :label="`Sube / baja al día ${lastForecastDay?.horizon ?? ''}`"
            icon="fa-scale-balanced"
            :value="`${NumberFormatUtil.formatProbability(lastForecastDay?.p_up ?? 0)} / ${NumberFormatUtil.formatProbability(1 - (lastForecastDay?.p_up ?? 0))}`"
            note="Casi igual de probable subir que bajar"
          />
        </div>
      </div>

      <template v-if="settlement && recommendedDay">
        <div class="row g-3">
          <!-- main chart -->
          <section class="col-xl-8">
            <div class="app-card h-100">
              <div class="card-body p-3 p-md-4">
                <p class="stat-label mb-1">Rango probable de la TRM</p>
                <h2 class="h6 fw-bold mb-1">{{ moveTitle }}</h2>
                <p class="text-secondary small mb-2">
                  <span class="legend-dot legend-up"></span>Por encima de hoy
                  <span class="legend-dot legend-down ms-3"></span>Por debajo · caja: 1 de 2
                  escenarios, línea: 9 de 10
                  <template v-if="forwardMarkers"> · punto: forward</template>
                </p>
                <div class="chart-lg">
                  <ForecastCandleChart
                    :candles="forecastCandles"
                    :reference="forecast.origin_trm"
                    reference-label="TRM hoy"
                    :markers="forwardMarkers"
                    description="Rango probable de la TRM en los próximos días hábiles"
                  />
                </div>
              </div>
            </div>
          </section>

          <!-- decision panel -->
          <section class="col-xl-4">
            <div class="app-card h-100 overflow-hidden">
              <div class="bg-brand-gradient px-3 px-md-4 py-3">
                <p class="text-uppercase small fw-semibold mb-1 opacity-75">Recomendación</p>
                <h2 class="h5 fw-bold mb-1">
                  <i class="fas fa-circle-check me-2" aria-hidden="true"></i>
                  Liquida el {{ DateFormatUtil.formatDay(recommendedDay.date) }}
                </h2>
                <p class="small mb-0">{{ recommendationLine }}</p>
              </div>
              <div class="card-body p-3 p-md-4">
                <p class="stat-label mb-1">Compara cómo liquidar</p>
                <p class="small text-secondary mb-3">
                  Resultado frente a {{ isImport ? 'pagar' : 'recibir' }} hoy
                  {{
                    NumberFormatUtil.formatCopMillions(
                      settlement.usd_amount * settlement.origin_trm,
                    )
                  }}. Barra: peor y mejor caso (9 de 10); línea: lo esperado.
                </p>
                <SettlementStrategyList :strategies="settlement.strategies" :target="target" />
              </div>
            </div>
          </section>
        </div>

        <!-- risk panels -->
        <div class="row g-3 row-cols-1 row-cols-lg-2 row-cols-xxl-3">
          <section class="col">
            <div class="app-card h-100">
              <div class="card-body p-3 p-md-4">
                <p class="stat-label mb-1">Escenarios</p>
                <h2 class="h6 fw-bold mb-2">{{ scenarioTitle }}</h2>
                <div v-if="lastForecastDay" class="mb-2">
                  <div
                    class="split-bar"
                    role="img"
                    :aria-label="`El dólar sube en ${NumberFormatUtil.formatProbability(lastForecastDay.p_up)} de los escenarios`"
                  >
                    <span :style="{ width: `${lastForecastDay.p_up * 100}%` }"></span>
                    <span :style="{ width: `${(1 - lastForecastDay.p_up) * 100}%` }"></span>
                  </div>
                </div>
                <div class="chart-sm">
                  <ForecastScenarioChart
                    :paths="forecast.sample_paths"
                    :days="windowForecastDays"
                    :origin="forecast.origin_trm"
                  />
                </div>
                <p class="text-secondary small mb-0 mt-2">
                  {{ forecast.sample_paths.length }} de
                  {{ NumberFormatUtil.formatNumber(forecast.n_paths, 0) }} escenarios simulados.
                </p>
              </div>
            </div>
          </section>

          <section class="col">
            <div class="app-card h-100">
              <div class="card-body p-3 p-md-4">
                <p class="stat-label mb-1">Mejor día</p>
                <h2 class="h6 fw-bold mb-1">{{ bestDayTitle }}</h2>
                <p class="text-secondary small mb-2">
                  Opción de que cada día tenga la TRM más {{ isImport ? 'baja' : 'alta' }}. En
                  verde, el recomendado.
                </p>
                <div class="chart-sm">
                  <SettlementBestDayChart :settlement="settlement" />
                </div>
              </div>
            </div>
          </section>

          <section class="col">
            <div class="app-card h-100">
              <div class="card-body p-3 p-md-4">
                <p class="stat-label mb-1">Riesgo de esperar</p>
                <h2 class="h6 fw-bold mb-1">{{ gainTitle }}</h2>
                <p class="text-secondary small mb-2">
                  <span class="legend-dot legend-up"></span>Ganas frente al día 1
                  <span class="legend-dot legend-down ms-3"></span>Pierdes · punto: lo esperado
                </p>
                <div class="chart-sm">
                  <SettlementGainChart :settlement="settlement" />
                </div>
              </div>
            </div>
          </section>

          <!-- price target -->
          <section class="col">
            <div class="app-card h-100">
              <div class="card-body p-3 p-md-4">
                <p class="stat-label mb-1">Precio objetivo</p>
                <h2 class="h6 fw-bold mb-2">
                  {{ targetTitle || 'Elige la TRM a la que quieres liquidar' }}
                </h2>
                <form
                  class="d-flex flex-wrap align-items-end gap-2 mb-2"
                  @submit.prevent="calculateTarget"
                >
                  <div class="flex-grow-1">
                    <label class="form-label small fw-semibold mb-1" for="target_trm">
                      {{ isImport ? 'Comprar' : 'Vender' }} si la TRM llega a
                    </label>
                    <input
                      id="target_trm"
                      v-model.number="targetTrm"
                      type="number"
                      min="1"
                      step="1"
                      class="form-control rounded-3"
                      required
                    />
                  </div>
                  <button
                    type="submit"
                    class="btn btn-outline-brand rounded-3 px-3"
                    :disabled="targetCalculating"
                  >
                    {{ targetCalculating ? 'Calculando…' : 'Probar' }}
                  </button>
                </form>
                <p v-if="targetErrorMessage" class="text-danger small mb-0">
                  {{ targetErrorMessage }}
                </p>
                <template v-else-if="target">
                  <div class="chart-sm">
                    <TargetReachChart :target="target" />
                  </div>
                  <p class="small text-secondary mb-0 mt-2">
                    Si no se alcanza, liquidas el día {{ target.window_days }}. Su resultado está en
                    "Compara cómo liquidar".
                  </p>
                </template>
              </div>
            </div>
          </section>

          <!-- market context -->
          <section class="col">
            <div class="app-card h-100">
              <div class="card-body p-3 p-md-4">
                <p class="stat-label mb-1">Mercado hoy</p>
                <h2 class="h6 fw-bold mb-2">Qué mueve al dólar en las últimas 2 semanas</h2>
                <div class="row g-2">
                  <div v-for="insight in insights" :key="insight.title" class="col-6">
                    <div class="insight-tile insight-compact h-100" :class="`tone-${insight.tone}`">
                      <p class="small text-secondary mb-1">
                        <i class="fas me-1" :class="insight.icon" aria-hidden="true"></i>
                        {{ insight.title }}
                      </p>
                      <p class="insight-value mb-0">{{ insight.value }}</p>
                    </div>
                  </div>
                </div>
                <p v-if="forecast.drivers_status !== 'ok'" class="text-secondary small mb-0 mt-2">
                  Hoy no pudimos consultar los indicadores internacionales.
                </p>
                <p v-else class="text-secondary small mb-0 mt-2">
                  Contexto, no predicción: la relación con la TRM es histórica.
                </p>
              </div>
            </div>
          </section>

          <!-- past weeks -->
          <section class="col">
            <div class="app-card h-100">
              <div class="card-body p-3 p-md-4">
                <p class="stat-label mb-1">Historia</p>
                <h2 class="h6 fw-bold mb-1">{{ historyTitle }}</h2>
                <p class="text-secondary small mb-2">
                  <span class="legend-dot legend-up"></span>Semana en que subió
                  <span class="legend-dot legend-down ms-3"></span>Bajó
                </p>
                <div class="chart-sm">
                  <ForecastCandleChart
                    :candles="historyCandles"
                    description="TRM semanal de las últimas semanas"
                  />
                </div>
              </div>
            </div>
          </section>
        </div>

        <!-- day by day, on demand -->
        <details class="app-card day-details">
          <summary class="card-body px-3 px-md-4 py-3 fw-bold">
            <i class="fas fa-table me-2 text-secondary" aria-hidden="true"></i>Detalle día a día
            <i
              class="fas fa-chevron-down text-secondary day-details-chevron"
              aria-hidden="true"
            ></i>
          </summary>
          <div class="table-responsive">
            <table class="table table-hover table-sm align-middle mb-0">
              <thead class="bg-body-tertiary">
                <tr>
                  <th class="px-3 py-2 header-cell border-0">Día</th>
                  <th class="px-3 py-2 header-cell border-0">TRM probable (9 de 10)</th>
                  <th class="px-3 py-2 header-cell border-0">Forward</th>
                  <th class="px-3 py-2 header-cell border-0">Sube en</th>
                  <th class="px-3 py-2 header-cell border-0">Probabilidad de ser el mejor</th>
                  <th class="px-3 py-2 header-cell border-0">Mejor / peor vs. día 1</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="day in settlement.days"
                  :key="day.horizon"
                  :class="{ 'fw-bold': day.horizon === settlement.recommended_horizon }"
                >
                  <td class="px-3 text-nowrap">
                    <i
                      v-if="day.horizon === settlement.recommended_horizon"
                      class="fas fa-circle-check text-up me-1"
                      aria-hidden="true"
                    ></i>
                    Día {{ day.horizon }} · {{ DateFormatUtil.formatDay(day.date) }}
                  </td>
                  <td class="px-3 text-nowrap">
                    {{ NumberFormatUtil.formatTrm(day.cop_low / settlement.usd_amount) }} –
                    {{ NumberFormatUtil.formatTrm(day.cop_high / settlement.usd_amount) }}
                  </td>
                  <td class="px-3">
                    {{
                      day.forward_trm === null ? '—' : NumberFormatUtil.formatTrm(day.forward_trm)
                    }}
                  </td>
                  <td class="px-3" :class="pUpOf(day.horizon) >= 0.5 ? 'text-up' : 'text-down'">
                    <i
                      class="fas me-1"
                      :class="pUpOf(day.horizon) >= 0.5 ? 'fa-arrow-up' : 'fa-arrow-down'"
                      aria-hidden="true"
                    ></i
                    >{{ NumberFormatUtil.formatProbability(pUpOf(day.horizon)) }}
                  </td>
                  <td class="px-3">{{ NumberFormatUtil.formatProbability(day.p_best) }}</td>
                  <td class="px-3 text-nowrap">
                    <template v-if="day.horizon === 1">Referencia</template>
                    <template v-else>
                      <span class="text-up">{{
                        NumberFormatUtil.formatSignedCopMillions(day.gain_high_cop)
                      }}</span>
                      /
                      <span class="text-down">{{
                        NumberFormatUtil.formatSignedCopMillions(day.gain_low_cop)
                      }}</span>
                    </template>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </details>
      </template>

      <p class="text-secondary small mb-0">
        <i class="fas fa-circle-info me-1" aria-hidden="true"></i>
        {{ NumberFormatUtil.formatNumber(forecast.n_paths, 0) }} escenarios simulados con la
        volatilidad reciente; no apostamos a una dirección. La TRM no incluye el margen de tu banco
        y el forward es indicativo. Prototipo académico (Maestría en Ciencia de Datos, EAFIT).
      </p>
    </div>
  </div>
</template>
