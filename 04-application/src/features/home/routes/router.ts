// internal application code imports
import HomeView from '@/features/home/views/HomeView.vue';

// constants
const ROUTE_PREFIX = '';

// main export
export default [
  {
    path: `${ROUTE_PREFIX}/`,
    name: 'home',
    component: HomeView,
    meta: { title: 'Inicio' },
  },
];
