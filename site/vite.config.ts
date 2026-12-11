import { defineConfig } from 'vite';

// base './' keeps asset paths relative: works on GitHub Pages subpaths and Cloudflare Pages root.
export default defineConfig({
  base: './',
  build: { outDir: 'dist', emptyOutDir: true },
});
