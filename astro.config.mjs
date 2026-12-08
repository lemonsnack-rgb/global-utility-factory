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

function loadQueueTimestamps() {
  /** @type {Map<string, string>} */
  const toolDates = new Map();
  let latestDate = '';
  try {
    const queuePath = path.resolve(process.cwd(), 'data/queue.json');
    if (fs.existsSync(queuePath)) {
      const parsed = JSON.parse(fs.readFileSync(queuePath, 'utf-8'));
      const items = Array.isArray(parsed?.items) ? parsed.items : [];
      for (const item of items) {
        const slug = typeof item?.slug === 'string' ? item.slug.trim() : '';
        const completedAt = typeof item?.completed_at === 'string' ? item.completed_at.trim() : '';
        if (slug && completedAt) {
          toolDates.set(slug, completedAt);
          if (!latestDate || completedAt > latestDate) {
            latestDate = completedAt;
          }
        }
      }
    }
  } catch {
    // Ignore read errors during config evaluation
  }
  return { toolDates, latestDate };
}

const { toolDates, latestDate } = loadQueueTimestamps();

// https://astro.build/config
export default defineConfig({
  site: resolveSiteUrl(),
  output: 'static',
  trailingSlash: 'always',
  integrations: [
    sitemap({
      /** @param {any} item */
      serialize(item) {
        const pathname = new URL(item.url).pathname;
        if (pathname === '/') {
          item.priority = 1.0;
          item.changefreq = 'daily';
          if (latestDate) item.lastmod = latestDate;
        } else if (pathname.startsWith('/tools/')) {
          const slug = pathname.replace(/^\/tools\/|\/$/g, '');
          const modDate = toolDates.get(slug) || latestDate;
          item.priority = 0.9;
          item.changefreq = 'weekly';
          if (modDate) item.lastmod = modDate;
        } else {
          item.priority = 0.5;
          item.changefreq = 'monthly';
          if (latestDate) item.lastmod = latestDate;
        }
        return item;
      },
    }),
  ],
  vite: {
    plugins: [tailwindcss()],
  },
});
