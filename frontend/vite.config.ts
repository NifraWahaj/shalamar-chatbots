/// <reference types="vitest/config" />
import path from 'node:path';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// The FastAPI server (src/shalamar/web.py). In development Vite serves the React pages and passes
// the API, the pictures and the chatbots' sources through to it, so one address works.
const backend = process.env.BACKEND_URL ?? 'http://127.0.0.1:8000';
const passThrough = ['/api', '/media', '/sources'];

export default defineConfig(({ command, mode }) => ({
  // Built files are served by FastAPI under /ui/ (src/shalamar/web.py); the pages keep their own paths.
  base: command === 'build' ? '/ui/' : '/',
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': path.resolve(import.meta.dirname, 'src') } },
  server: {
    port: 5173,
    strictPort: true,
    proxy: Object.fromEntries(passThrough.map((p) => [p, { target: backend, changeOrigin: false }])),
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    // Source maps for staging, to debug; not shipped to the live system.
    sourcemap: mode !== 'production',
    assetsDir: 'assets',
    rollupOptions: {
      output: {
        // The framework changes rarely: its own file stays cached across releases of the pages.
        manualChunks(id) {
          if (/node_modules\/(react|react-dom|scheduler|react-router|@tanstack)\//.test(id))
            return 'framework';
          if (id.includes('node_modules/')) return 'vendor';
        },
      },
    },
  },
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    css: false,
    restoreMocks: true,
    testTimeout: 20_000,
    // Half the cores: the tests finish sooner than with every core, which over-commits a machine
    // that is also running a browser, the editor and the other half of `make test`.
    maxWorkers: '50%',
    // Node 25's own experimental localStorage would hide the browser one jsdom provides.
    execArgv: ['--no-experimental-webstorage'],
    coverage: {
      provider: 'v8',
      include: ['src/**/*.{ts,tsx}'],
      exclude: [
        'src/components/ui/**',
        'src/api/schema.d.ts',
        'src/test/**',
        'src/bots/*/test/**',
        'src/main.tsx',
        '**/*.test.*',
      ],
    },
  },
}));
