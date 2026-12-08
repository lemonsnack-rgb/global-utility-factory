import type { APIRoute } from 'astro';

export const GET: APIRoute = ({ site }) => {
  const baseUrl = site ?? new URL('https://global-utility-factory.pages.dev');
  const sitemapUrl = new URL('sitemap-index.xml', baseUrl).href;
  const llmsUrl = new URL('llms.txt', baseUrl).href;
  const body = `User-agent: *\nAllow: /\n\nSitemap: ${sitemapUrl}\n# LLM Directory: ${llmsUrl}\n`;

  return new Response(body, {
    status: 200,
    headers: {
      'Content-Type': 'text/plain; charset=utf-8',
    },
  });
};
