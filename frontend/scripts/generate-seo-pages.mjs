import { mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const scriptDirectory = path.dirname(fileURLToPath(import.meta.url));
const frontendDirectory = path.resolve(scriptDirectory, '..');
const outputDirectory = path.join(frontendDirectory, 'dist');
const siteOrigin = (process.env.VITE_SITE_URL || 'https://www.adsenze.site').replace(/\/+$/, '');
const pageMetadata = JSON.parse(
  await readFile(path.join(frontendDirectory, 'seo-pages.json'), 'utf8'),
);
const template = await readFile(path.join(outputDirectory, 'index.html'), 'utf8');

function escapeHtml(value) {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('"', '&quot;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;');
}

for (const [route, metadata] of Object.entries(pageMetadata)) {
  const canonicalUrl = `${siteOrigin}${route === '/' ? '/' : route}`;
  const robots = metadata.noindex ? 'noindex, nofollow' : 'index, follow';
  const replacements = [
    [/<title>.*?<\/title>/, `<title>${escapeHtml(metadata.title)}</title>`],
    [
      /<meta name="description" content=".*?"\s*\/>/,
      `<meta name="description" content="${escapeHtml(metadata.description)}" />`,
    ],
    [
      /<meta name="robots" content=".*?"\s*\/>/,
      `<meta name="robots" content="${robots}" />`,
    ],
    [
      /<link rel="canonical" href=".*?"\s*\/>/,
      `<link rel="canonical" href="${escapeHtml(canonicalUrl)}" />`,
    ],
    [
      /<meta property="og:title" content=".*?"\s*\/>/,
      `<meta property="og:title" content="${escapeHtml(metadata.title)}" />`,
    ],
    [
      /<meta property="og:description" content=".*?"\s*\/>/,
      `<meta property="og:description" content="${escapeHtml(metadata.description)}" />`,
    ],
    [
      /<meta property="og:url" content=".*?"\s*\/>/,
      `<meta property="og:url" content="${escapeHtml(canonicalUrl)}" />`,
    ],
    [
      /<meta name="twitter:title" content=".*?"\s*\/>/,
      `<meta name="twitter:title" content="${escapeHtml(metadata.title)}" />`,
    ],
    [
      /<meta name="twitter:description" content=".*?"\s*\/>/,
      `<meta name="twitter:description" content="${escapeHtml(metadata.description)}" />`,
    ],
  ];

  let html = template;
  for (const [pattern, replacement] of replacements) {
    if (!pattern.test(html)) {
      throw new Error(`SEO HTML template is missing a required tag for ${route}.`);
    }
    html = html.replace(pattern, replacement);
  }

  const routeDirectory = route === '/'
    ? outputDirectory
    : path.join(outputDirectory, ...route.split('/').filter(Boolean));
  await mkdir(routeDirectory, { recursive: true });
  await writeFile(path.join(routeDirectory, 'index.html'), html);
}
