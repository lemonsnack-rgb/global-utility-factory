import fs from 'node:fs';
import path from 'node:path';

export interface CatalogTool {
  slug: string;
  title: string;
  shortDescription: string;
  description: string;
  category: string;
  affiliateCategory: 'hr' | 'edtech' | 'procurement' | 'dev';
  badge: string;
  modes: string[];
  workflowType: string;
  completedAt: string;
}

const VALID_AFFILIATES = new Set(['hr', 'edtech', 'procurement', 'dev']);

function titleCase(raw: string): string {
  return raw
    .split('-')
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

function normalizeAffiliate(val: unknown): CatalogTool['affiliateCategory'] {
  if (typeof val === 'string') {
    const clean = val.trim().toLowerCase();
    if (VALID_AFFILIATES.has(clean)) {
      return clean as CatalogTool['affiliateCategory'];
    }
  }
  return 'hr';
}

export function getPublishedTools(): CatalogTool[] {
  const cwd = process.cwd();
  const toolsDir = path.resolve(cwd, 'src/pages/tools');
  const queuePath = path.resolve(cwd, 'data/queue.json');

  const diskSlugs = new Set<string>();
  if (fs.existsSync(toolsDir)) {
    for (const entry of fs.readdirSync(toolsDir, { withFileTypes: true })) {
      if (entry.isFile() && entry.name.endsWith('.astro')) {
        diskSlugs.add(entry.name.replace(/\.astro$/, ''));
      }
    }
  }

  const bySlug = new Map<string, CatalogTool>();

  if (fs.existsSync(queuePath)) {
    try {
      const parsed = JSON.parse(fs.readFileSync(queuePath, 'utf-8')) as {
        items?: Array<Record<string, unknown>>;
      };
      const items = Array.isArray(parsed?.items) ? parsed.items : [];
      for (const item of items) {
        const slug = typeof item.slug === 'string' ? item.slug.trim() : '';
        if (!slug || !diskSlugs.has(slug)) {
          continue;
        }
        const modesRaw = Array.isArray(item.modes)
          ? item.modes.filter((m): m is string => typeof m === 'string' && m.trim().length > 0)
          : [];
        const shortDesc =
          typeof item.shortDescription === 'string' && item.shortDescription.trim()
            ? item.shortDescription.trim()
            : '100% browser-local analytical utility with zero server uploads.';
        const desc =
          typeof item.description === 'string' && item.description.trim()
            ? item.description.trim()
            : shortDesc;

        bySlug.set(slug, {
          slug,
          title:
            typeof item.title === 'string' && item.title.trim()
              ? item.title.trim()
              : titleCase(slug),
          shortDescription: shortDesc,
          description: desc,
          category:
            typeof item.category === 'string' && item.category.trim()
              ? item.category.trim()
              : 'Client-Side Utilities',
          affiliateCategory: normalizeAffiliate(item.affiliateCategory),
          badge:
            typeof item.badge === 'string' && item.badge.trim()
              ? item.badge.trim()
              : '100% Local',
          modes: modesRaw.length > 0 ? modesRaw : ['Local Execution'],
          workflowType:
            typeof item.workflowType === 'string' && item.workflowType.trim()
              ? item.workflowType.trim()
              : 'Client-Side Analysis',
          completedAt:
            typeof item.completed_at === 'string' ? item.completed_at.trim() : '',
        });
      }
    } catch {
      // Fallback to disk scan entries below
    }
  }

  for (const slug of diskSlugs) {
    if (!bySlug.has(slug)) {
      const filePath = path.join(toolsDir, `${slug}.astro`);
      let fallbackIso = '';
      try {
        fallbackIso = fs.statSync(filePath).mtime.toISOString();
      } catch {
        fallbackIso = '';
      }
      bySlug.set(slug, {
        slug,
        title: titleCase(slug),
        shortDescription: '100% browser-local analytical utility with zero server uploads.',
        description: '100% browser-local analytical utility with zero server uploads.',
        category: 'Client-Side Utilities',
        affiliateCategory: 'hr',
        badge: '100% Local',
        modes: ['Local Execution'],
        workflowType: 'Client-Side Analysis',
        completedAt: fallbackIso,
      });
    }
  }

  return Array.from(bySlug.values()).sort((a, b) => a.title.localeCompare(b.title));
}

export function getRelatedTools(
  currentSlug: string,
  affiliateCategory: string,
  limit = 3,
): CatalogTool[] {
  const all = getPublishedTools().filter((tool) => tool.slug !== currentSlug);
  const targetAff = affiliateCategory.trim().toLowerCase();
  const sameCategory = all.filter((tool) => tool.affiliateCategory === targetAff);
  const others = all.filter((tool) => tool.affiliateCategory !== targetAff);
  return [...sameCategory, ...others].slice(0, Math.max(0, limit));
}
