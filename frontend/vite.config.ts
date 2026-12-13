/// <reference types="vitest/config" />
import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const backend = 'http://127.0.0.1:8765'
const proxied = ['/api', '/admin/api', '/frame', '/assets', '/ae', '/demo', '/static/logo.png', '/static/icon.png']

const staticDemo = process.env.VITE_STATIC_DEMO === '1'

const staticDemoHtmlPlugin = {
  name: 'keepframe-static-demo-html',
  transformIndexHtml(html: string) {
    return html
      .replace('href="/static/icon.png"', 'href="./icon.png"')
      .replace(
        '<title>Keepframe</title>',
        `<title>Keepframe — Interactive Review Demo</title>
    <meta name="description" content="Explore Keepframe's frame-accurate 2D motion graphics analysis, detection masks, appearance tracks, and keep constraints in your browser." />
    <meta property="og:title" content="Keepframe — Interactive Review Demo" />
    <meta property="og:description" content="Inspect measured 2D motion graphics layers, OCR text tracks, and keep constraints directly in your browser." />
    <meta property="og:image" content="https://westernbear.github.io/Keepframe/social-preview.png" />`,
      )
  },
}

export default defineConfig({
  base: staticDemo ? './' : '/static/app/',
  plugins: staticDemo ? [react(), tailwindcss(), staticDemoHtmlPlugin] : [react(), tailwindcss()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  build: {
    outDir: staticDemo ? '../site' : '../keepframe/web/static/app',
    emptyOutDir: !staticDemo,
    chunkSizeWarningLimit: 900,
  },
  server: { proxy: Object.fromEntries(proxied.map((p) => [p, backend])) },
  test: { environment: 'jsdom', include: ['src/**/*.test.ts', 'src/**/*.test.tsx'] },
})
