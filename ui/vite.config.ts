/**
 * Builds the standalone page (app/) into dist-app/ with relative URLs, so a host can
 * serve it under any path. `npm run build:app` (scripts/build-app.mjs) runs this.
 */
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  root: 'app',
  base: './',
  plugins: [react()],
  publicDir: false,
  resolve: { dedupe: ['react', 'react-dom'] },
  build: { outDir: '../dist-app', emptyOutDir: true, sourcemap: false },
});
