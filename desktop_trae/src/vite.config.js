import { defineConfig } from 'vite';

export default defineConfig({
  root: '.',
  build: {
    outDir: '../dist',
    emptyOutDir: true,
    target: 'es2020',
    sourcemap: false,
  },
  server: {
    port: 5183,
    strictPort: true,
    host: '127.0.0.1',
    proxy: {
      '/jobs': 'http://127.0.0.1:55601',
      '/healthz': 'http://127.0.0.1:55601',
      '/runtime': 'http://127.0.0.1:55601',
      '/ws': {
        target: 'ws://127.0.0.1:55601',
        ws: true,
        changeOrigin: true,
      },
    },
  },
  clearScreen: false,
});
