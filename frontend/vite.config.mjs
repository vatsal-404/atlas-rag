import { defineConfig } from 'vite';
export default defineConfig({base:'/next/',build:{outDir:'../app/static/next',emptyOutDir:true},server:{proxy:{'/api':'http://127.0.0.1:8000'}}});
