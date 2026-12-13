import logo from '../../../site_k/images/fooderLogo.png';

type BrandProps = {
  compact?: boolean;
  className?: string;
};

export function Brand({ compact = false, className = '' }: BrandProps) {
  return (
    <a className={`brand ${compact ? 'brand--compact' : ''} ${className}`} href="/">
      <img src={logo} alt="Adsenze" />
    </a>
  );
}
