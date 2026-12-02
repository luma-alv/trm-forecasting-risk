// external libraries imports
import { createRouter, createWebHistory } from 'vue-router';

// internal application code imports
import forecastRouter from '@/features/forecast/routes/router.js';
import homeRouter from '@/features/home/routes/router.js';

// main code execution
const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    ...homeRouter,
    ...forecastRouter,
    { path: '/:pathMatch(.*)*', redirect: { name: 'home' } },
  ],
  scrollBehavior(to) {
    if (to.hash) {
      return {
        el: to.hash,
        behavior: 'smooth',
      };
    }

    return { top: 0 };
  },
});

// main export
export default router;
