import { createContext, useContext, useMemo, type PropsWithChildren } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Navigate, useLocation } from 'react-router-dom';
import { ApiError, apiRequest } from './api';

export type CurrentUser = {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  status: string;
  email_verified: boolean;
  two_factor_enabled: boolean;
  is_staff: boolean;
};

type AuthContextValue = {
  user: CurrentUser | null;
  isLoading: boolean;
  error: unknown;
  refresh: () => Promise<void>;
  setUser: (user: CurrentUser) => void;
  clear: () => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);
export const authQueryKey = ['auth', 'me'] as const;

export function AuthProvider({ children }: PropsWithChildren) {
  const client = useQueryClient();
  const query = useQuery<CurrentUser | null, Error>({
    queryKey: authQueryKey,
    queryFn: async () => {
      try {
        const response = await apiRequest<{ user: CurrentUser }>('/auth/me/');
        return response.user;
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    retry: false,
    staleTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: 'always',
  });
  const value = useMemo<AuthContextValue>(() => ({
    user: query.data ?? null,
    isLoading: query.isLoading,
    error: query.error,
    refresh: async () => { await query.refetch(); },
    setUser: (user) => { client.setQueryData(authQueryKey, user); },
    clear: () => { client.setQueryData(authQueryKey, null); },
  }), [client, query.data, query.error, query.isLoading, query.refetch]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be used within AuthProvider.');
  return value;
}

export function AuthenticatedRoute({ children }: PropsWithChildren) {
  const auth = useAuth();
  const location = useLocation();
  if (auth.isLoading) return <div className="route-loading" role="status">Checking your secure session…</div>;
  if (auth.user) return children;
  if (auth.error) {
    return <section className="content-width"><p role="alert">Could not verify your session. Refresh the page or try again.</p></section>;
  }
  return <Navigate to="/user/login" replace state={{ from: location.pathname }} />;
}
