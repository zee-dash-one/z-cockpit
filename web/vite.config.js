import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';

// A SPA é servida em /cockpit/ pelo nginx. Em dev, /cockpit/api vai para o FastAPI local.
export default defineConfig({
  base: '/cockpit/',
  plugins: [svelte()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/cockpit/api': {
        target: 'http://127.0.0.1:9090',
        rewrite: (path) => path.replace(/^\/cockpit/, ''),
      },
    },
  },
  build: { outDir: 'dist', emptyOutDir: true },
});
