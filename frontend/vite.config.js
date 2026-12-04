import { defineConfig } from 'vite';
export default defineConfig({ publicDir: false, build: {outDir:'public/assets',emptyOutDir:true,rollupOptions:{input:'resources/app.ts',output:{entryFileNames:'app.js',assetFileNames:'[name][extname]'}}} });
