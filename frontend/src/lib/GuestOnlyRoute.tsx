import type { PropsWithChildren } from 'react';
import { Navigate } from 'react-router-dom';
import { useAuth } from './auth';

export function GuestOnlyRoute({ children }: PropsWithChildren) {
  const auth = useAuth();
  if (auth.isLoading) return <div className="route-loading" role="status">Checking your secure session…</div>;
  if (auth.user) return <Navigate to="/user/dashboard" replace />;
  if (auth.error) {
    return <section className="content-width"><p role="alert">Could not verify your session. Refresh the page or try again.</p></section>;
  }
  return children;
}
