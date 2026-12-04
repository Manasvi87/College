import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const djangoTarget = 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      '/api': djangoTarget,
      '/admin': djangoTarget,
      '/login': djangoTarget,
      '/change-password': djangoTarget,
      '/forgot-password': djangoTarget,
      '/student': djangoTarget,
      '/teaching-staff': djangoTarget,
      '/non-teaching-staff': djangoTarget,
      '/finance': djangoTarget,
      '/super-admin': djangoTarget,
      '/portal.js': djangoTarget,
    },
  },
})
