import '@/assets/main.css';

// external libraries imports
import { createApp } from 'vue';

// internal application code imports
import App from '@/app/App.vue';
import router from '@/app/router.js';

// main code execution
const app = createApp(App);

app.use(router);

app.mount('#app');
