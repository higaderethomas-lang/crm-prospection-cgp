import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react-swc";
import path from "path";

/** L'origine de l'API que l'application joint (`VITE_API_URL`, défaut de
 *  `lib/url-api.ts`). Le proxy la suit. */
function origineApi(mode: string): string {
  const { VITE_API_URL } = loadEnv(mode, process.cwd(), "VITE_");
  try {
    return new URL(VITE_API_URL || "http://localhost:8021/api/v1").origin;
  } catch {
    return "http://localhost:8021";
  }
}

// https://vitejs.dev/config/
export default defineConfig(({ mode }) => ({
  server: {
    host: "::",
    port: 5183,
    strictPort: true,
    hmr: {
      overlay: false,
    },
    // `/api/*` vers le back. Ce n'est PAS le chemin des appels de
    // l'application : elle joint l'API en absolu par `VITE_API_URL`. C'est le
    // chemin des URL que le BACK compose sur l'adresse publique du front
    // (images de signature de mail) : sans ce proxy elles tapaient le serveur
    // Vite, qui répond l'index HTML.
    proxy: {
      "/api": {
        target: origineApi(mode),
        changeOrigin: true,
      },
    },
  },
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
}));
