<script setup lang="ts">
// external libraries imports
import { computed, onMounted, ref } from 'vue';

// internal application code imports
import ForecastCandleChart from '@/features/forecast/components/ForecastCandleChart.vue';
import ForecastScenarioChart from '@/features/forecast/components/ForecastScenarioChart.vue';
import SettlementBestDayChart from '@/features/forecast/components/SettlementBestDayChart.vue';
import SettlementGainChart from '@/features/forecast/components/SettlementGainChart.vue';
import { OPERATION_ENUM_OPTIONS } from '@/features/forecast/enums/operationEnum.js';
import type ForecastInterface from '@/features/forecast/interfaces/ForecastInterface.js';
import type SettlementInterface from '@/features/forecast/interfaces/SettlementInterface.js';
import type { SettlementRequest } from '@/features/forecast/interfaces/SettlementInterface.js';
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

const recommendationLines = computed(() => {
  const plan = settlement.value;
  const day = recommendedDay.value;
  const last = lastDay.value;
  if (!plan || !day) {
    return [];
  }
  const lines =
    plan.recommended_horizon === 1
      ? [
          `Esperar no mejora tu precio: la ventaja esperada es de solo ${NumberFormatUtil.formatCop(plan.max_expected_gain_cop)}.`,
        ]
      : [
          `Esperar al día ${day.horizon} te deja en promedio ${NumberFormatUtil.formatCop(day.expected_gain_cop)} más; ganas en ${NumberFormatUtil.formatProbability(day.p_gain)} de los escenarios.`,
        ];
  if (last && last.horizon > 1) {
    lines.push(
      `Esperar al día ${last.horizon} sí aumenta tu riesgo: de ${NumberFormatUtil.formatSignedCopMillions(last.gain_low_cop)} a ${NumberFormatUtil.formatSignedCopMillions(last.gain_high_cop)}.`,
    );
  }
  return lines;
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
  } finally {
    calculating.value = false;
  }
}

function pUpOf(horizon: number): number {
  return forecast.value?.days.find((day) => day.horizon === horizon)?.p_up ?? 0;
}
</script>

<template>
  <div class="px-3 px-md-5 pt-3 pb-5">
    <PageHeader title="Planear operación" :breadcrumbs="BREADCRUMBS" :context="context" />

    <div v-if="loading" class="app-card">
      <div class="card-body p-4 text-secondary">Cargando…</div>
    </div>

    <div v-else-if="loadErrorMessage" class="app-card">
      <div class="card-body p-4 text-danger">{{ loadErrorMessage }}</div>
    </div>

    <div v-else-if="forecast" class="d-flex flex-column gap-4">
      <div
        v-if="actionErrorMessage"
        class="alert alert-danger border-0 shadow-sm mb-0"
        role="alert"
      >
        {{ actionErrorMessage }}
      </div>

      <!-- the client's operation -->
      <form class="app-card" @submit.prevent="calculate">
        <div class="card-body p-4">
          <h2 class="h5 fw-bold mb-3">Cuéntanos tu operación</h2>
          <div class="row g-3 align-items-end">
            <div class="col-md-4">
              <label class="form-label fw-semibold text-body" for="operation">
                Tipo de operación <span class="required-mark" aria-hidden="true">*</span>
              </label>
              <select
                id="operation"
                v-model="form.operation"
                class="form-select rounded-3"
                required
              >
                <option
                  v-for="option in OPERATION_ENUM_OPTIONS"
                  :key="option.value"
                  :value="option.value"
                >
                  {{ option.label }}
                </option>
              </select>
            </div>
            <div class="col-md-3">
              <label class="form-label fw-semibold text-body" for="usd_amount">
                Monto en dólares (USD) <span class="required-mark" aria-hidden="true">*</span>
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
            <div class="col-md-3">
              <label class="form-label fw-semibold text-body" for="window_days">
                Puedes liquidar en los próximos
                <span class="required-mark" aria-hidden="true">*</span>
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
                class="btn btn-brand rounded-3 px-4 py-2 d-inline-flex align-items-center justify-content-center gap-2"
                :disabled="calculating"
              >
                <i class="fas fa-calculator" aria-hidden="true"></i>
                {{ calculating ? 'Calculando…' : 'Calcular' }}
              </button>
            </div>
          </div>
          <p class="text-secondary small mb-0 mt-3">* Campo obligatorio</p>
        </div>
      </form>

      <template v-if="settlement && recommendedDay">
        <!-- recommendation -->
        <section class="app-card overflow-hidden">
          <div class="bg-brand-gradient p-4">
            <p class="text-uppercase small fw-semibold mb-1 opacity-75">Nuestra recomendación</p>
            <h2 class="h2 fw-bold mb-3">
              <i class="fas fa-circle-check me-2" aria-hidden="true"></i>
              Liquida el {{ DateFormatUtil.formatDay(recommendedDay.date) }} (día
              {{ recommendedDay.horizon }})
            </h2>
            <ul class="list-unstyled mb-0 d-grid gap-1">
              <li v-for="line in recommendationLines" :key="line">
                <i class="fas fa-angle-right me-2" aria-hidden="true"></i>{{ line }}
              </li>
            </ul>
          </div>
          <div class="card-body p-4">
            <div class="row g-3">
              <div class="col-md-4">
                <p class="stat-label mb-1">{{ isImport ? 'Pagas' : 'Recibes' }} hoy</p>
                <p class="stat-value mb-0">
                  {{ NumberFormatUtil.formatCop(settlement.usd_amount * settlement.origin_trm) }}
                </p>
                <p class="small text-secondary mb-0">
                  Con la TRM vigente: $ {{ NumberFormatUtil.formatTrm(settlement.origin_trm) }}
                </p>
              </div>
              <div class="col-md-4">
                <p class="stat-label mb-1">Esperado el día {{ recommendedDay.horizon }}</p>
                <p class="stat-value mb-0">
                  {{ NumberFormatUtil.formatCop(recommendedDay.expected_cop) }}
                </p>
                <p class="small text-secondary mb-0">
                  9 de 10 escenarios:
                  {{ NumberFormatUtil.formatCopMillions(recommendedDay.cop_low) }} a
                  {{ NumberFormatUtil.formatCopMillions(recommendedDay.cop_high) }}
                </p>
              </div>
              <div v-if="lastDay && lastDay.horizon > 1" class="col-md-4">
                <p class="stat-label mb-1">Si esperas al día {{ lastDay.horizon }}</p>
                <p class="stat-value mb-0">
                  <span class="text-up">{{
                    NumberFormatUtil.formatSignedCopMillions(lastDay.gain_high_cop)
                  }}</span>
                  <span class="text-secondary fw-normal"> / </span>
                  <span class="text-down">{{
                    NumberFormatUtil.formatSignedCopMillions(lastDay.gain_low_cop)
                  }}</span>
                </p>
                <p class="small text-secondary mb-0">Mejor y peor caso (9 de 10 escenarios)</p>
              </div>
            </div>
          </div>
        </section>

        <div class="row g-4">
          <!-- scenarios -->
          <section class="col-lg-6">
            <div class="app-card h-100">
              <div class="card-body p-4">
                <h2 class="h5 fw-bold mb-3">{{ scenarioTitle }}</h2>
                <div v-if="lastForecastDay" class="mb-3">
                  <div class="d-flex justify-content-between small fw-semibold mb-1">
                    <span class="text-up">
                      <i class="fas fa-arrow-up" aria-hidden="true"></i>
                      Sube en {{ NumberFormatUtil.formatProbability(lastForecastDay.p_up) }}
                    </span>
                    <span class="text-down">
                      Baja en {{ NumberFormatUtil.formatProbability(1 - lastForecastDay.p_up) }}
                      <i class="fas fa-arrow-down" aria-hidden="true"></i>
                    </span>
                  </div>
                  <div
                    class="split-bar"
                    role="img"
                    :aria-label="`El dólar sube en ${NumberFormatUtil.formatProbability(lastForecastDay.p_up)} de los escenarios`"
                  >
                    <span :style="{ width: `${lastForecastDay.p_up * 100}%` }"></span>
                    <span :style="{ width: `${(1 - lastForecastDay.p_up) * 100}%` }"></span>
                  </div>
                </div>
                <ForecastScenarioChart
                  :paths="forecast.sample_paths"
                  :days="windowForecastDays"
                  :origin="forecast.origin_trm"
                />
                <p class="text-secondary small mb-0 mt-2">
                  {{ forecast.sample_paths.length }} de
                  {{ NumberFormatUtil.formatNumber(forecast.n_paths, 0) }} escenarios simulados.
                </p>
              </div>
            </div>
          </section>

          <!-- where the dollar could go -->
          <section class="col-lg-6">
            <div class="app-card h-100">
              <div class="card-body p-4">
                <h2 class="h5 fw-bold mb-1">{{ moveTitle }}</h2>
                <p class="text-secondary small mb-3">
                  <span class="legend-dot legend-up"></span>Por encima de la TRM vigente
                  <span class="legend-dot legend-down ms-3"></span>Por debajo · caja: 1 de 2
                  escenarios, línea: 9 de 10
                </p>
                <ForecastCandleChart
                  :candles="forecastCandles"
                  :reference="forecast.origin_trm"
                  reference-label="TRM vigente"
                  description="Rango probable de la TRM en los próximos días hábiles"
                />
              </div>
            </div>
          </section>

          <!-- which day is best -->
          <section class="col-lg-6">
            <div class="app-card h-100">
              <div class="card-body p-4">
                <h2 class="h5 fw-bold mb-1">{{ bestDayTitle }}</h2>
                <p class="text-secondary small mb-3">
                  Opción de que cada día tenga la TRM más {{ isImport ? 'baja' : 'alta' }}. En
                  verde, el día recomendado.
                </p>
                <SettlementBestDayChart :settlement="settlement" />
              </div>
            </div>
          </section>

          <!-- gain or loss of waiting -->
          <section class="col-lg-6">
            <div class="app-card h-100">
              <div class="card-body p-4">
                <h2 class="h5 fw-bold mb-1">{{ gainTitle }}</h2>
                <p class="text-secondary small mb-3">
                  <span class="legend-dot legend-up"></span>Ganas frente al día 1
                  <span class="legend-dot legend-down ms-3"></span>Pierdes · punto: resultado
                  esperado
                </p>
                <SettlementGainChart :settlement="settlement" />
              </div>
            </div>
          </section>
        </div>

        <!-- day by day -->
        <section class="app-card">
          <div class="card-body p-4 pb-2">
            <h2 class="h5 fw-bold mb-0">Tu operación, día a día</h2>
          </div>
          <div class="table-responsive">
            <table class="table table-hover align-middle mb-0">
              <thead class="bg-body-tertiary">
                <tr>
                  <th class="px-4 py-3 header-cell border-0">Día</th>
                  <th class="px-4 py-3 header-cell border-0">TRM probable (9 de 10)</th>
                  <th class="px-4 py-3 header-cell border-0">El dólar sube en</th>
                  <th class="px-4 py-3 header-cell border-0">Opción de ser el mejor</th>
                  <th class="px-4 py-3 header-cell border-0">Mejor / peor caso vs. día 1</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="day in settlement.days"
                  :key="day.horizon"
                  :class="{ 'fw-bold': day.horizon === settlement.recommended_horizon }"
                >
                  <td class="px-4 text-nowrap">
                    <i
                      v-if="day.horizon === settlement.recommended_horizon"
                      class="fas fa-circle-check text-up me-1"
                      aria-hidden="true"
                    ></i>
                    Día {{ day.horizon }} · {{ DateFormatUtil.formatDay(day.date) }}
                  </td>
                  <td class="px-4 text-nowrap">
                    {{ NumberFormatUtil.formatTrm(day.cop_low / settlement.usd_amount) }} –
                    {{ NumberFormatUtil.formatTrm(day.cop_high / settlement.usd_amount) }}
                  </td>
                  <td class="px-4" :class="pUpOf(day.horizon) >= 0.5 ? 'text-up' : 'text-down'">
                    {{ NumberFormatUtil.formatProbability(pUpOf(day.horizon)) }}
                  </td>
                  <td class="px-4">{{ NumberFormatUtil.formatProbability(day.p_best) }}</td>
                  <td class="px-4 text-nowrap">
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
        </section>
      </template>

      <div class="row g-4">
        <!-- market context -->
        <section class="col-lg-6">
          <div class="app-card h-100">
            <div class="card-body p-4">
              <h2 class="h5 fw-bold mb-3">Claves del mercado hoy</h2>
              <div class="row g-2 mb-3">
                <div v-for="insight in insights" :key="insight.title" class="col-sm-6">
                  <div class="insight-tile h-100" :class="`tone-${insight.tone}`">
                    <p class="small text-secondary mb-1">
                      <i class="fas me-1" :class="insight.icon" aria-hidden="true"></i>
                      {{ insight.title }}
                    </p>
                    <p class="insight-value mb-0">{{ insight.value }}</p>
                    <p class="small mb-0">{{ insight.note }}</p>
                  </div>
                </div>
              </div>
              <p v-if="forecast.drivers_status !== 'ok'" class="text-secondary small mb-0">
                Hoy no pudimos consultar los indicadores internacionales.
              </p>
              <p v-else class="text-secondary small mb-0">
                Cambios de las últimas 2 semanas. La presión viene de la relación histórica con la
                TRM: da contexto, no predice.
              </p>
            </div>
          </div>
        </section>

        <!-- past weeks -->
        <section class="col-lg-6">
          <div class="app-card h-100">
            <div class="card-body p-4">
              <h2 class="h5 fw-bold mb-1">{{ historyTitle }}</h2>
              <p class="text-secondary small mb-3">
                <span class="legend-dot legend-up"></span>Semana en que subió
                <span class="legend-dot legend-down ms-3"></span>Semana en que bajó
              </p>
              <ForecastCandleChart
                :candles="historyCandles"
                description="TRM semanal de las últimas semanas"
              />
            </div>
          </div>
        </section>
      </div>

      <!-- how to read this -->
      <section class="app-card">
        <div class="card-body p-4">
          <h2 class="h5 fw-bold mb-3">Así se construye el pronóstico</h2>
          <ul class="mb-0 d-grid gap-2">
            <li>
              {{ NumberFormatUtil.formatNumber(forecast.n_paths, 0) }} escenarios del dólar,
              simulados con su volatilidad reciente.
            </li>
            <li>
              No apostamos a una dirección: nadie la anticipa de forma confiable. Medimos cuánto se
              puede mover.
            </li>
            <li>La TRM no incluye el margen de tu banco.</li>
            <li>
              Prototipo académico (Maestría en Ciencia de Datos, EAFIT): no reemplaza un forward.
            </li>
          </ul>
        </div>
      </section>
    </div>
  </div>
</template>
