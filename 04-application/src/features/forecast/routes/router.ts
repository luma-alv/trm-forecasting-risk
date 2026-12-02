// internal application code imports
import ForecastIndexView from '@/features/forecast/views/ForecastIndexView.vue';

// constants
const ROUTE_PREFIX = '/pronostico';

// main export
export default [
  {
    path: `${ROUTE_PREFIX}/`,
    name: 'forecast.index',
    component: ForecastIndexView,
    meta: { title: 'Planear operación' },
  },
];
