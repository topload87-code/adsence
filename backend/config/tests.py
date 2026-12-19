from django.test import TestCase, override_settings


@override_settings(FRONTEND_BASE_URL='https://www.example.test/')
class SeoEndpointTests(TestCase):
    def test_sitemap_contains_only_public_routes_and_uses_configured_domain(self):
        response = self.client.get('/sitemap.xml')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/xml; charset=utf-8')
        self.assertContains(response, '<loc>https://www.example.test/</loc>')
        self.assertContains(response, '<loc>https://www.example.test/plans</loc>')
        self.assertContains(response, '<loc>https://www.example.test/policy/privacy-policy</loc>')
        self.assertNotContains(response, '/user/')
        self.assertNotContains(response, '/api/')

    def test_robots_declares_sitemap_and_blocks_private_routes(self):
        response = self.client.get('/robots.txt')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/plain; charset=utf-8')
        self.assertContains(response, 'Sitemap: https://www.example.test/sitemap.xml')
        self.assertContains(response, 'Disallow: /admin/')
        self.assertContains(response, 'Disallow: /api/')
        self.assertContains(response, 'Disallow: /user/')
