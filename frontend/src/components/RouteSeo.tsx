import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import pageMetadata from '../../seo-pages.json';

const siteOrigin = (import.meta.env.VITE_SITE_URL || 'https://www.adsenze.site').replace(/\/+$/, '');
const defaultMetadata = {
  title: 'Adsenze | PTC Advertising and Publisher Platform',
  description: 'Adsenze connects advertisers and publishers through pay-to-click advertising, campaign management, and publisher rewards.',
  noindex: true,
};

function setMeta(attribute: 'name' | 'property', key: string, content: string) {
  let element = document.head.querySelector<HTMLMetaElement>(`meta[${attribute}="${key}"]`);
  if (!element) {
    element = document.createElement('meta');
    element.setAttribute(attribute, key);
    document.head.append(element);
  }
  element.content = content;
}

export function RouteSeo() {
  const { pathname } = useLocation();
  const normalizedPath = pathname === '/' ? '/' : pathname.replace(/\/+$/, '');

  useEffect(() => {
    const metadata = pageMetadata[normalizedPath as keyof typeof pageMetadata] ?? defaultMetadata;
    const canonicalUrl = `${siteOrigin}${normalizedPath === '/' ? '/' : normalizedPath}`;
    const robots = 'noindex' in metadata && metadata.noindex
      ? 'noindex, nofollow'
      : 'index, follow';

    document.title = metadata.title;
    setMeta('name', 'description', metadata.description);
    setMeta('name', 'robots', robots);
    setMeta('property', 'og:title', metadata.title);
    setMeta('property', 'og:description', metadata.description);
    setMeta('property', 'og:url', canonicalUrl);
    setMeta('name', 'twitter:title', metadata.title);
    setMeta('name', 'twitter:description', metadata.description);

    let canonical = document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]');
    if (!canonical) {
      canonical = document.createElement('link');
      canonical.rel = 'canonical';
      document.head.append(canonical);
    }
    canonical.href = canonicalUrl;
  }, [normalizedPath]);

  return null;
}
