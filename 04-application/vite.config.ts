import { fileURLToPath, URL } from 'node:url';

import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';

// https://vite.dev/config/
export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  // in development /api goes to the API on :8000; in Docker nginx does the same
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
});
