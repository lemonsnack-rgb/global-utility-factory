import type { APIRoute } from 'astro';
import { getPublishedTools } from '../utils/toolsCatalog';

export const GET: APIRoute = ({ site }) => {
  const baseUrl = (site ? site.toString() : 'https://global-utility-factory.pages.dev').replace(/\/$/, '');
  const tools = getPublishedTools();

  const lines: string[] = [
    '# ZeroCloud Tools (ZeroCloud Global Utility Factory)',
    '',
    '> 100% client-side, zero-upload privacy-first browser utilities for HR blind recruiting, academic grading rubrics, procurement/compliance audits, and developer workflows.',
    '',
    `- Website: ${baseUrl}/`,
    `- Sitemap: ${baseUrl}/sitemap-index.xml`,
    `- Architecture: ${baseUrl}/about/`,
    `- Privacy Policy: ${baseUrl}/privacy/`,
    '',
    '## Core Engineering Guarantees',
    '- Zero Server Egress: All regex parsing, PII redaction, Jaccard/rubric scoring, and CSV/TXT Blob exports execute strictly inside local browser RAM.',
    '- Bidirectional Workflows: Submitter/Candidate pre-checks paired with Evaluator/Reviewer batch redaction and scoring rubrics.',
    '- 1:N Multi-Document Matrices: Side-by-side comparison across multiple candidate packets, essays, or vendor clauses.',
    '',
    `## Published Browser Utilities (${tools.length})`,
    '',
  ];

  for (const tool of tools) {
    lines.push(`### ${tool.title}`);
    lines.push(`- URL: ${baseUrl}/tools/${tool.slug}/`);
    lines.push(`- Category: ${tool.category}`);
    lines.push(`- Modes: ${tool.modes.join(' | ')}`);
    lines.push(`- Summary: ${tool.description}`);
    lines.push('');
  }

  return new Response(lines.join('\n'), {
    status: 200,
    headers: {
      'Content-Type': 'text/plain; charset=utf-8',
    },
  });
};
