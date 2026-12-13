import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Bell,
  ChevronDown,
  ChevronRight,
  CircleHelp,
  CreditCard,
  Gauge,
  HandCoins,
  LogOut,
  Menu,
  MousePointer2,
  Network,
  Sprout,
  Shield,
  ShieldCheck,
  UserRound,
  Wallet,
  X,
} from 'lucide-react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { Brand } from './Brand';
import { EmptyState, Modal, Notice } from './Primitives';
import { apiRequest, getApiErrorMessage } from '../lib/api';
import { useAuth } from '../lib/auth';
import { useCurrentSubscription } from '../lib/subscriptions';

const publicNavigation = [
  { label: 'Home', to: '/' },
  { label: 'About', to: '/about' },
  { label: 'Plans', to: '/plans' },
  { label: 'Blogs', to: '/blog' },
  { label: 'Contact', to: '/contact' },
  { label: 'Login', to: '/user/login' },
];

export function PublicLayout() {
  const [menuOpen, setMenuOpen] = useState(false);
  const { user, isLoading } = useAuth();
  const navigation = isLoading
    ? publicNavigation.filter((item) => item.label !== 'Login')
    : user
      ? [...publicNavigation.filter((item) => item.label !== 'Login'), { label: 'Dashboard', to: '/user/dashboard' }]
      : publicNavigation;
  return (
    <div className="public-shell">
      <header className="public-header">
        <div className="public-header-inner">
          <Brand />
          <button
            aria-label={menuOpen ? 'Close navigation' : 'Open navigation'}
            aria-expanded={menuOpen}
            className="mobile-menu-toggle"
            type="button"
            onClick={() => setMenuOpen((open) => !open)}
          >
            {menuOpen ? <X size={25} /> : <Menu size={25} />}
          </button>
          <nav className={`public-nav ${menuOpen ? 'public-nav--open' : ''}`} aria-label="Main navigation">
            {navigation.map(({ label, to }) => (
              <NavLink
                key={to}
                to={to}
                end={to === '/'}
                onClick={() => setMenuOpen(false)}
                className={({ isActive }) => (isActive ? 'public-nav-link is-active' : 'public-nav-link')}
              >
                {label}
              </NavLink>
            ))}
            <Link
              className="button button--solid nav-cta"
              to={isLoading ? '/' : user ? '/user/dashboard' : '/user/register'}
              aria-disabled={isLoading}
              tabIndex={isLoading ? -1 : 0}
              onClick={() => setMenuOpen(false)}
            >
              {isLoading ? 'Loading account…' : user ? 'Open Dashboard' : 'Get Started'}
            </Link>
            <span className="language-control" aria-label="Current language">
              <span className="flag-us" aria-hidden="true">US</span>
              EN
            </span>
          </nav>
        </div>
      </header>
      <main className="public-main"><Outlet /></main>
      <PublicFooter />
    </div>
  );
}

export function PublicFooter() {
  return (
    <footer className="public-footer">
      <div className="footer-inner">
        <div className="footer-about">
          <Brand />
          <p>
            Introducing Adsenze, a trusted Pay-to-Click (PTC) platform designed to reward users for
            their attention. By viewing verified advertisements, users can earn in a transparent
            environment.
          </p>
        </div>
        <div className="footer-column">
          <h2>Quick Link</h2>
          <Link to="/plans">Plans</Link>
          <Link to="/blog">Blogs</Link>
          <Link to="/contact">Contact</Link>
        </div>
        <div className="footer-column">
          <h2>Privacy and Terms</h2>
          <Link to="/policy/support-policy">Support Policy</Link>
          <Link to="/policy/payment-policy">Payment Policy</Link>
          <Link to="/policy/privacy-policy">Privacy Policy</Link>
        </div>
        <div className="footer-column footer-contact">
          <h2>Contact Info</h2>
          <span>1600 Amphitheatre Parkway, Mountain View, CA, 94043</span>
          <a href="tel:+498006279909">+49 800 6279909</a>
          <a href="mailto:Adsenze@Google.com">Adsenze@Google.com</a>
        </div>
      </div>
      <div className="footer-copyright">
        <span>Copyright © 2026. All Rights Reserved By <Link to="/">Adsenze</Link></span>
      </div>
    </footer>
  );
}

type NavItem = {
  label: string;
  icon: typeof Gauge;
  to?: string;
  children?: { label: string; to: string }[];
};

const dashboardNavigation: NavItem[] = [
  { label: 'Dashboard', icon: Gauge, to: '/user/dashboard' },
  {
    label: 'Deposit',
    icon: Wallet,
    children: [
      { label: 'Deposit Now', to: '/user/deposit' },
      { label: 'Deposit History', to: '/user/deposit/history' },
    ],
  },
  {
    label: 'Withdraw',
    icon: CreditCard,
    children: [
      { label: 'Withdraw Now', to: '/user/withdraw' },
      { label: 'Withdraw History', to: '/user/withdraw/history' },
    ],
  },
  {
    label: 'PTC',
    icon: MousePointer2,
    children: [
      { label: 'Ads', to: '/user/ptc' },
      { label: 'My Ads', to: '/user/ptc/my-ads' },
      { label: 'Clicks', to: '/user/ptc/clicks' },
    ],
  },
  {
    label: 'Referral',
    icon: Network,
    children: [
      { label: 'Commissions', to: '/user/commissions' },
      { label: 'Referred Users', to: '/user/referred-users' },
    ],
  },
  { label: 'Transactions', icon: HandCoins, to: '/user/transactions' },
  { label: 'Admin dashboard', icon: ShieldCheck, to: '/admin/dashboard' },
  {
    label: 'Help & Support',
    icon: CircleHelp,
    children: [
      { label: 'Support Ticket', to: '/ticket' },
      { label: 'New Ticket', to: '/ticket/new' },
    ],
  },
];

const pageTitles: Record<string, string> = {
  '/user/dashboard': 'Dashboard',
  '/admin/dashboard': 'Admin Dashboard',
  '/user/deposit': 'Deposit Methods',
  '/user/deposit/history': 'Deposit History',
  '/user/withdraw': 'Withdraw Money',
  '/user/withdraw/history': 'Withdrawal Log',
  '/user/transactions': 'Transactions',
  '/user/ptc': 'PTC Ads',
  '/user/ptc/clicks': 'PTC Clicks',
  '/user/ptc/my-ads': 'My Ads',
  '/user/commissions': 'Commissions',
  '/user/referred-users': 'Referred Users',
  '/user/profile-setting': 'Profile Setting',
  '/user/change-password': 'Change Password',
  '/user/twofactor': '2FA Security',
  '/ticket': 'Support Tickets',
  '/ticket/new': 'Open Ticket',
};

export function DashboardLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [expanded, setExpanded] = useState<string[]>([]);
  const [layoutError, setLayoutError] = useState<string | null>(null);
  const location = useLocation();
  const navigate = useNavigate();
  const auth = useAuth();
  const currentSubscription = useCurrentSubscription(auth.user?.id);
  const queryClient = useQueryClient();
  const notificationQuery = useQuery({
    queryKey: ['notifications', 'me', 1],
    queryFn: () => apiRequest<{ count: number; results: { id: string; title: string; message: string; read_at: string | null; created_at: string }[] }>('/notifications/?page_size=25'),
    enabled: notificationsOpen,
  });
  const unreadCount = notificationQuery.data?.results.filter((item) => !item.read_at).length ?? 0;
  const signOut = async () => {
    try {
      await apiRequest('/auth/logout/', { method: 'POST' });
      auth.clear();
      queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== 'auth' });
      navigate('/user/login', { replace: true });
    } catch (error) {
      setLayoutError(getApiErrorMessage(error));
    }
  };
  const markNotificationRead = async (id: string) => {
    try {
      await apiRequest(`/notifications/${id}/read/`, { method: 'POST' });
      await queryClient.invalidateQueries({ queryKey: ['notifications', 'me'] });
    } catch (error) {
      setLayoutError(getApiErrorMessage(error));
    }
  };
  const title = pageTitles[location.pathname] ?? 'Account';

  const toggleGroup = (label: string) => {
    setExpanded((current) => current.includes(label)
      ? current.filter((entry) => entry !== label)
      : [...current, label]);
  };

  return (
    <div className={`dashboard-shell ${sidebarOpen ? 'dashboard-shell--menu-open' : ''}`}>
      {sidebarOpen ? (
        <button className="sidebar-backdrop" aria-label="Close navigation" onClick={() => setSidebarOpen(false)} />
      ) : null}
      <aside className="dashboard-sidebar">
        <div className="dashboard-brand"><Brand /></div>
        <nav className="dashboard-nav" aria-label="Account navigation">
          {dashboardNavigation.filter((item) => item.to !== '/admin/dashboard' || auth.user?.is_staff).map((item) => {
            const Icon = item.icon;
            const childActive = item.children?.some((child) => child.to === location.pathname) ?? false;
            const open = expanded.includes(item.label) || childActive;
            return (
              <div className="sidebar-group" key={item.label}>
                {item.to ? (
                  <NavLink
                    to={item.to}
                  end
                    className={({ isActive }) => `sidebar-link ${isActive ? 'is-active' : ''}`}
                    onClick={() => setSidebarOpen(false)}
                  >
                    <Icon size={20} /><span>{item.label}</span>
                  </NavLink>
                ) : (
                  <button
                    type="button"
                    className={`sidebar-link ${open ? 'is-expanded' : ''}`}
                    aria-expanded={open}
                    onClick={() => toggleGroup(item.label)}
                  >
                    <Icon size={20} /><span>{item.label}</span>
                    {open ? <ChevronDown className="sidebar-chevron" size={17} /> : <ChevronRight className="sidebar-chevron" size={17} />}
                  </button>
                )}
                {item.children && open ? (
                  <div className="sidebar-subnav">
                    {item.children.map((child) => (
                      <NavLink
                        key={child.to}
                        to={child.to}
                        end
                        className={({ isActive }) => `sidebar-sublink ${isActive ? 'is-active' : ''}`}
                        onClick={() => setSidebarOpen(false)}
                      >
                        <span className="sidebar-radio" />{child.label}
                      </NavLink>
                    ))}
                  </div>
                ) : null}
              </div>
            );
          })}
          <button
            className="sidebar-link"
            type="button"
            onClick={() => { setSidebarOpen(false); void signOut(); }}
          >
            <LogOut size={20} /><span>Logout</span>
          </button>
        </nav>
        <div className="sidebar-copyright">
          Copyright © 2026. All Rights Reserved By <Link to="/">Adsenze</Link>
        </div>
      </aside>
      <section className="dashboard-main">
        <header className="dashboard-topbar">
          <h1>{title}</h1>
          <div className="dashboard-topbar-actions">
            {currentSubscription.isSuccess && !currentSubscription.isFetching && !currentSubscription.data ? (
              <Link className="button button--outline new-plan-button" to="/plans">
                <Sprout className="plan-mark" aria-hidden="true" size={18} /> New Plan
              </Link>
            ) : null}
            <button
              className="account-menu-button"
              type="button"
              aria-expanded={accountOpen}
              onClick={() => {
                setAccountOpen((open) => !open);
                setNotificationsOpen(false);
              }}
            >
              {auth.user ? `${auth.user.first_name} ${auth.user.last_name}` : 'Account'} <ChevronDown size={17} />
            </button>
            <button
              className="icon-button notification-button"
              type="button"
              aria-label={`Notifications${unreadCount ? `, ${unreadCount} unread` : ''}`}
              onClick={() => {
                setNotificationsOpen(true);
                setAccountOpen(false);
              }}
            >
              <Bell size={20} />
            </button>
            <button
              className="dashboard-menu-toggle"
              type="button"
              aria-label={sidebarOpen ? 'Close menu' : 'Open menu'}
              aria-expanded={sidebarOpen}
              onClick={() => setSidebarOpen((open) => !open)}
            >
              {sidebarOpen ? <X size={27} /> : <Menu size={27} />}
            </button>
          </div>
          {accountOpen ? (
            <div className="topbar-popover account-popover">
              <Link to="/user/profile-setting" onClick={() => setAccountOpen(false)}><UserRound size={17} /> Profile setting</Link>
              <Link to="/user/change-password" onClick={() => setAccountOpen(false)}><Shield size={17} /> Change password</Link>
              <Link to="/user/twofactor" onClick={() => setAccountOpen(false)}><Shield size={17} /> 2FA security</Link>
            </div>
          ) : null}
        </header>
        <main className="dashboard-content">
          {layoutError ? <Notice kind="error">{layoutError}</Notice> : null}
          <Outlet />
        </main>
      </section>
      {notificationsOpen ? (
        <Modal title="Notifications" onClose={() => setNotificationsOpen(false)}>
          {notificationQuery.isLoading ? <p role="status">Loading notifications…</p> : null}
          {notificationQuery.isError ? <p role="alert">{getApiErrorMessage(notificationQuery.error)}</p> : null}
          {notificationQuery.data?.results.length === 0 ? <EmptyState title="No notifications" /> : null}
          <div className="notification-list">
            {notificationQuery.data?.results.map((notification) => (
              <article className={notification.read_at ? '' : 'notification-unread'} key={notification.id}>
                <strong>{notification.title}</strong>
                <p>{notification.message}</p>
                <time dateTime={notification.created_at}>{new Date(notification.created_at).toLocaleString()}</time>
                {!notification.read_at ? <button type="button" onClick={() => void markNotificationRead(notification.id)}>Mark read</button> : null}
              </article>
            ))}
          </div>
        </Modal>
      ) : null}
    </div>
  );
}
