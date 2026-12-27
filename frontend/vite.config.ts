import { lingui } from '@lingui/vite-plugin'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// In development, Vite serves the frontend and forwards /api to the backend.
// In the container, the backend serves the built files itself.
export default defineConfig({
  plugins: [
    react(),
    // Compiles the catalogs. The production build holds a phrase's id only, its text comes from
    // the catalog: `npm run lint` fails when a catalog lacks a phrase.
    lingui({ macroTransform: true, failOnCompileError: true }),
  ],
  test: { setupFiles: ['./src/i18n.setup.ts'] },
  server: {
    // Always 5173: fail if it is taken rather than moving to the next free port.
    port: 5173,
    strictPort: true,
    proxy: {
      // The browser's Host is kept, so the backend builds addresses the browser can open, such
      // as the OpenID Connect redirect URI (http://localhost:5173/api/auth/oidc/callback).
      '/api': { target: process.env.PLANLAYER_API_URL ?? 'http://localhost:8000', changeOrigin: false },
    },
  },
})
