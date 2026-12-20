import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { GuestOnlyRoute } from './GuestOnlyRoute';

const mocks = vi.hoisted(() => ({
  useAuth: vi.fn(),
}));

vi.mock('./auth', () => ({
  useAuth: mocks.useAuth,
}));

describe('GuestOnlyRoute', () => {
  beforeEach(() => {
    mocks.useAuth.mockReset();
  });

  it.each(['/user/login', '/user/register'])('redirects authenticated users from %s to the dashboard', (path) => {
    mocks.useAuth.mockReturnValue({ user: { id: 'user-1' }, isLoading: false, error: null });

    render(
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/user/login" element={<GuestOnlyRoute><p>Sign in</p></GuestOnlyRoute>} />
          <Route path="/user/register" element={<GuestOnlyRoute><p>Sign up</p></GuestOnlyRoute>} />
          <Route path="/user/dashboard" element={<p>Dashboard</p>} />
        </Routes>
      </MemoryRouter>,
    );

    expect(screen.getByText('Dashboard')).toBeInTheDocument();
    expect(screen.queryByText('Sign in')).not.toBeInTheDocument();
    expect(screen.queryByText('Sign up')).not.toBeInTheDocument();
  });

  it('keeps the login page available to logged-out users', () => {
    mocks.useAuth.mockReturnValue({ user: null, isLoading: false, error: null });

    render(
      <MemoryRouter initialEntries={['/user/login']}>
        <Routes>
          <Route path="/user/login" element={<GuestOnlyRoute><p>Sign in</p></GuestOnlyRoute>} />
          <Route path="/user/dashboard" element={<p>Dashboard</p>} />
        </Routes>
      </MemoryRouter>,
    );

    expect(screen.getByText('Sign in')).toBeInTheDocument();
  });
});
