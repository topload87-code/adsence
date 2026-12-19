import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes, Link } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { RouteSeo } from './RouteSeo';

describe('RouteSeo', () => {
  it('updates titles, canonical URLs, and indexing directives when routes change', async () => {
    render(
      <MemoryRouter initialEntries={['/plans']}>
        <RouteSeo />
        <Routes>
          <Route path="/plans" element={<Link to="/user/login">Open sign in</Link>} />
          <Route path="/user/login" element={<p>Sign in</p>} />
        </Routes>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(document.title).toBe('Adsenze Plans | Publisher Platform Membership');
    });
    expect(document.querySelector('link[rel="canonical"]')).toHaveAttribute(
      'href',
      'https://www.adsenze.site/plans',
    );
    expect(document.querySelector('meta[name="robots"]')).toHaveAttribute('content', 'index, follow');

    fireEvent.click(screen.getByRole('link', { name: 'Open sign in' }));

    await waitFor(() => {
      expect(document.title).toBe('Sign In | Adsenze');
    });
    expect(document.querySelector('meta[name="robots"]')).toHaveAttribute('content', 'noindex, nofollow');
  });
});
