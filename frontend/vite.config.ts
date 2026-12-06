import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The backend only allows http://localhost:5173 and http://localhost:3000 (CORS + cookie login).
// strictPort makes Vite fail loudly instead of silently moving to another port.
export default defineConfig({
  plugins: [react()],
  server: { host: 'localhost', port: 5173, strictPort: true },
  preview: { host: 'localhost', port: 5173, strictPort: true },
})
