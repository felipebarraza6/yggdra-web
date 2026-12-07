import { defineConfig } from "astro/config";

// GitHub Pages: https://felipebarraza6.github.io/yggdra-web/
// El build (npm run build) conserva el base de Pages.
// `npm run dev` define YGGDRA_DEV=1 para servir en la raíz: http://localhost:4321/
const localRoot = process.env.YGGDRA_DEV === "1";

export default defineConfig({
  site: "https://felipebarraza6.github.io",
  base: localRoot ? "/" : "/yggdra-web",
  trailingSlash: "always",
  build: {
    format: "directory",
  },
});
