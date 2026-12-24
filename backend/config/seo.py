from xml.etree import ElementTree

from django.conf import settings
from django.http import HttpResponse


PUBLIC_PATHS = (
    '/',
    '/about',
    '/blog',
    '/contact',
    '/plans',
    '/policy/payment-policy',
    '/policy/privacy-policy',
    '/policy/support-policy',
)
SITEMAP_NAMESPACE = 'http://www.sitemaps.org/schemas/sitemap/0.9'


def sitemap(request):
    root = ElementTree.Element(
        'urlset',
        xmlns=SITEMAP_NAMESPACE,
    )
    base_url = settings.FRONTEND_BASE_URL.rstrip('/')
    for path in PUBLIC_PATHS:
        entry = ElementTree.SubElement(root, 'url')
        ElementTree.SubElement(entry, 'loc').text = f'{base_url}{path}'

    content = ElementTree.tostring(root, encoding='utf-8', xml_declaration=True)
    return HttpResponse(content, content_type='application/xml; charset=utf-8')


def robots(request):
    base_url = settings.FRONTEND_BASE_URL.rstrip('/')
    content = '\n'.join((
        'User-agent: *',
        'Allow: /',
        'Disallow: /admin/',
        'Disallow: /api/',
        'Disallow: /user/',
        f'Sitemap: {base_url}/sitemap.xml',
        '',
    ))
    return HttpResponse(content, content_type='text/plain; charset=utf-8')
