import react from '@vitejs/plugin-react'
import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'

/**
 * A hosted build must know where the API is. Without this check Vite would quietly bake in the local
 * default (http://localhost:8000) and the live site would call the visitor's own machine, which fails in a
 * confusing way. Vercel sets VERCEL=1 while building, so only hosted builds are checked: a local
 * `npm run build` without a .env file still works.
 */
function requireHostedApiUrl(mode: string): void {
  if (!process.env.VERCEL) return
  const url =
    process.env.VITE_API_BASE_URL ?? loadEnv(mode, process.cwd(), 'VITE_').VITE_API_BASE_URL ?? ''
  if (!/^https:\/\/[^/\s]+/i.test(url.trim())) {
    throw new Error(
      "VITE_API_BASE_URL must be set to the backend's https:// address in the Vercel project settings " +
        `(got "${url.trim()}"). Set it and redeploy: Vite reads it when the site is built.`,
    )
  }
}

export default defineConfig(({ command, mode }) => {
  if (command === 'build') requireHostedApiUrl(mode)
  return {
    plugins: [react()],
    server: {
      port: 5173,
      // The backend's CORS allow-list names this exact origin. Fail loudly if the port is
      // taken instead of silently moving to 5174, where every API call would be blocked.
      strictPort: true,
    },
    test: {
      environment: 'jsdom',
      setupFiles: ['./src/test/setup.ts'],
      // The dashboard tests render the whole page and click through several states each. They take about a
      // second alone but several times that when every test file runs in parallel, so 5 s is too tight.
      testTimeout: 20_000,
      // Fixed values keep tests independent of any developer's local .env file.
      env: {
        VITE_API_BASE_URL: 'http://api.test',
        VITE_GOOGLE_MAPS_API_KEY: '',
      },
    },
  }
})
