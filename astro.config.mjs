// @ts-check
import fs from 'node:fs';
import path from 'node:path';
import { defineConfig } from 'astro/config';
import tailwindcss from '@tailwindcss/vite';
import sitemap from '@astrojs/sitemap';

function resolveSiteUrl() {
  if (process.env.SITE_URL && process.env.SITE_URL.trim()) {
    return process.env.SITE_URL.trim().replace(/\/$/, '');
  }
  try {
    const cfgPath = path.resolve(process.cwd(), 'site.config.json');
    if (fs.existsSync(cfgPath)) {
      const parsed = JSON.parse(fs.readFileSync(cfgPath, 'utf-8'));
      if (parsed?.siteUrlConfirmed && typeof parsed?.siteUrl === 'string' && parsed.siteUrl.trim()) {
        return parsed.siteUrl.trim().replace(/\/$/, '');
      }
    }
  } catch {
    // fallback below
  }
  if (process.env.CF_PAGES_URL && process.env.CF_PAGES_URL.trim()) {
    return process.env.CF_PAGES_URL.trim().replace(/\/$/, '');
  }
  return 'https://global-utility-factory.pages.dev';
}

// https://astro.build/config
export default defineConfig({
  site: resolveSiteUrl(),
  output: 'static',
  integrations: [sitemap()],
  vite: {
    plugins: [tailwindcss()]
  }
});