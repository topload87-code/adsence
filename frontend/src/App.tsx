import { lazy, Suspense, type PropsWithChildren } from 'react';
import { Link, Navigate, Route, Routes } from 'react-router-dom';
import { DashboardLayout, PublicLayout } from './components/Layouts';
import { RouteSeo } from './components/RouteSeo';
import { AuthenticatedRoute, useAuth } from './lib/auth';
import { GuestOnlyRoute } from './lib/GuestOnlyRoute';

const accountPages = () => import('./pages/AccountPages');
const publicPages = () => import('./pages/PublicPages');
const authPages = () => import('./pages/AuthPages');
const HomePage = lazy(() => publicPages().then((module) => ({ default: module.HomePage })));
const AboutPage = lazy(() => publicPages().then((module) => ({ default: module.AboutPage })));
const BlogPage = lazy(() => publicPages().then((module) => ({ default: module.BlogPage })));
const ContactPage = lazy(() => publicPages().then((module) => ({ default: module.ContactPage })));
const PlansPage = lazy(() => publicPages().then((module) => ({ default: module.PlansPage })));
const PolicyPage = lazy(() => publicPages().then((module) => ({ default: module.PolicyPage })));
const LoginPage = lazy(() => authPages().then((module) => ({ default: module.LoginPage })));
const RegisterPage = lazy(() => authPages().then((module) => ({ default: module.RegisterPage })));
const EmailVerificationPage = lazy(() => authPages().then((module) => ({ default: module.EmailVerificationPage })));
const ChangePasswordPage = lazy(() => accountPages().then((module) => ({ default: module.ChangePasswordPage })));
const CommissionsPage = lazy(() => accountPages().then((module) => ({ default: module.CommissionsPage })));
const DashboardPage = lazy(() => accountPages().then((module) => ({ default: module.DashboardPage })));
const DepositHistoryPage = lazy(() => accountPages().then((module) => ({ default: module.DepositHistoryPage })));
const DepositPage = lazy(() => accountPages().then((module) => ({ default: module.DepositPage })));
const MyAdsPage = lazy(() => accountPages().then((module) => ({ default: module.MyAdsPage })));
const NewTicketPage = lazy(() => accountPages().then((module) => ({ default: module.NewTicketPage })));
const PtcAdsPage = lazy(() => accountPages().then((module) => ({ default: module.PtcAdsPage })));
const PtcClicksPage = lazy(() => accountPages().then((module) => ({ default: module.PtcClicksPage })));
const ProfilePage = lazy(() => accountPages().then((module) => ({ default: module.ProfilePage })));
const ReferredUsersPage = lazy(() => accountPages().then((module) => ({ default: module.ReferredUsersPage })));
const TicketListPage = lazy(() => accountPages().then((module) => ({ default: module.TicketListPage })));
const TransactionsPage = lazy(() => accountPages().then((module) => ({ default: module.TransactionsPage })));
const TwoFactorPage = lazy(() => accountPages().then((module) => ({ default: module.TwoFactorPage })));
const WithdrawHistoryPage = lazy(() => accountPages().then((module) => ({ default: module.WithdrawHistoryPage })));
const WithdrawPage = lazy(() => accountPages().then((module) => ({ default: module.WithdrawPage })));
const AdminDashboardPage = lazy(() => import('./pages/AdminDashboardPage').then((module) => ({ default: module.AdminDashboardPage })));

function StaffOnly({ children }: PropsWithChildren) {
  const { user } = useAuth();
  return user?.is_staff ? children : <Navigate to="/user/dashboard" replace />;
}

function NotFoundPage() {
  return (
    <section className="not-found-page content-width">
      <p className="eyebrow">404</p>
      <h1>Page not found</h1>
      <p>The page you requested does not exist.</p>
      <Link to="/" className="button button--solid">Return home</Link>
    </section>
  );
}

export default function App() {
  return (
    <>
      <RouteSeo />
      <Suspense fallback={<div className="route-loading" role="status">Loading page…</div>}>
        <Routes>
          <Route element={<PublicLayout />}>
            <Route path="/" element={<HomePage />} />
            <Route path="/about" element={<AboutPage />} />
            <Route path="/blog" element={<BlogPage />} />
            <Route path="/contact" element={<ContactPage />} />
            <Route path="/plans" element={<PlansPage />} />
            <Route path="/policy/payment-policy" element={<PolicyPage policyKey="payment-policy" />} />
            <Route path="/policy/privacy-policy" element={<PolicyPage policyKey="privacy-policy" />} />
            <Route path="/policy/support-policy" element={<PolicyPage policyKey="support-policy" />} />
            <Route path="/user/login" element={<GuestOnlyRoute><LoginPage /></GuestOnlyRoute>} />
            <Route path="/user/register" element={<GuestOnlyRoute><RegisterPage /></GuestOnlyRoute>} />
            <Route path="/user/verify-email" element={<EmailVerificationPage />} />
            <Route path="/not-found" element={<NotFoundPage />} />
          </Route>
          <Route element={<AuthenticatedRoute><DashboardLayout /></AuthenticatedRoute>}>
            <Route path="/ticket" element={<TicketListPage />} />
            <Route path="/ticket/new" element={<NewTicketPage />} />
            <Route path="/user/change-password" element={<ChangePasswordPage />} />
            <Route path="/user/commissions" element={<CommissionsPage />} />
            <Route path="/user/dashboard" element={<DashboardPage />} />
            <Route path="/site/dashboard" element={<StaffOnly><AdminDashboardPage /></StaffOnly>} />
            <Route path="/admin/dashboard" element={<Navigate to="/site/dashboard" replace />} />
            <Route path="/user/deposit" element={<DepositPage />} />
            <Route path="/user/deposit/history" element={<DepositHistoryPage />} />
            <Route path="/user/profile-setting" element={<ProfilePage />} />
            <Route path="/user/ptc" element={<PtcAdsPage />} />
            <Route path="/user/ptc/clicks" element={<PtcClicksPage />} />
            <Route path="/user/ptc/my-ads" element={<MyAdsPage />} />
            <Route path="/user/referred-users" element={<ReferredUsersPage />} />
            <Route path="/user/transactions" element={<TransactionsPage />} />
            <Route path="/user/twofactor" element={<TwoFactorPage />} />
            <Route path="/user/withdraw" element={<WithdrawPage />} />
            <Route path="/user/withdraw/history" element={<WithdrawHistoryPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/not-found" replace />} />
        </Routes>
      </Suspense>
    </>
  );
}
