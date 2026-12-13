import type { ButtonHTMLAttributes, PropsWithChildren, ReactNode } from 'react';
import { AlertCircle, CheckCircle2, Info, LoaderCircle, Search } from 'lucide-react';

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'solid' | 'outline' | 'text';
  busy?: boolean;
};

export function Button({
  children,
  className = '',
  variant = 'solid',
  busy = false,
  disabled,
  ...props
}: ButtonProps) {
  return (
    <button
      className={`button button--${variant} ${className}`}
      disabled={disabled || busy}
      {...props}
    >
      {busy ? <LoaderCircle aria-hidden className="spin" size={17} /> : null}
      {children}
    </button>
  );
}

export function PageTitle({
  children,
  action,
  subtitle,
}: {
  children: ReactNode;
  action?: ReactNode;
  subtitle?: string;
}) {
  return (
    <div className="page-title-row">
      <div>
        <h2 className="page-title">{children}</h2>
        {subtitle ? <p className="page-subtitle">{subtitle}</p> : null}
      </div>
      {action ? <div className="page-title-action">{action}</div> : null}
    </div>
  );
}

export function Notice({
  kind = 'info',
  children,
  className = '',
}: PropsWithChildren<{ kind?: 'info' | 'error' | 'success'; className?: string }>) {
  const Icon = kind === 'error' ? AlertCircle : kind === 'success' ? CheckCircle2 : Info;
  return (
    <div className={`notice notice--${kind} ${className}`} role={kind === 'error' ? 'alert' : 'status'}>
      <Icon aria-hidden size={18} />
      <div>{children}</div>
    </div>
  );
}

export function PreviewNotice() {
  return (
    <Notice className="preview-notice">
      <strong>Preview mode.</strong> Account data and actions are not connected to a backend.
    </Notice>
  );
}

export function EmptyState({
  title = 'No data found',
  description,
  icon,
}: {
  title?: string;
  description?: string;
  icon?: ReactNode;
}) {
  return (
    <div className="empty-state">
      {icon ? <span className="empty-state-icon">{icon}</span> : null}
      <strong>{title}</strong>
      {description ? <p>{description}</p> : null}
    </div>
  );
}

export function SearchBox({
  value,
  onChange,
  onSubmit,
  placeholder = 'Search',
}: {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  placeholder?: string;
}) {
  return (
    <form
      className="search-box"
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit();
      }}
    >
      <input
        aria-label={placeholder}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
      />
      <Button type="submit" aria-label="Search">
        <Search size={18} />
      </Button>
    </form>
  );
}

export function Modal({
  title,
  children,
  onClose,
}: PropsWithChildren<{ title: string; onClose: () => void }>) {
  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="modal-title"
      >
        <div className="modal-header">
          <h2 id="modal-title">{title}</h2>
          <button className="icon-button" type="button" aria-label="Close dialog" onClick={onClose}>
            ×
          </button>
        </div>
        <div className="modal-content">{children}</div>
      </section>
    </div>
  );
}
