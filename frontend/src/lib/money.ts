function parseDecimal(value: string) {
  const match = /^([+-]?)(\d+)(?:\.(\d*))?$/.exec(value.trim());
  if (!match) return null;
  return {
    negative: match[1] === '-',
    whole: match[2],
    fraction: match[3] ?? '',
  };
}

function trimFraction(whole: string, fraction: string) {
  const normalizedFraction = fraction.replace(/0+$/, '');
  return normalizedFraction ? `${whole}.${normalizedFraction}` : whole;
}

export function formatCurrency(value: string | number, currency = 'USD'): string {
  const code = currency.toUpperCase();
  const parsed = parseDecimal(String(value));
  if (!parsed) return `${String(value)} ${code}`;

  if (code === 'USD') {
    const cents = BigInt(parsed.whole) * 100n + BigInt(parsed.fraction.padEnd(2, '0').slice(0, 2) || '0');
    const rounded = cents + (parsed.fraction[2] && parsed.fraction[2] >= '5' ? 1n : 0n);
    const whole = (rounded / 100n).toString();
    const fraction = (rounded % 100n).toString().padStart(2, '0');
    const amount = trimFraction(whole, fraction);
    return parsed.negative && rounded > 0n ? `-$${amount}` : `$${amount}`;
  }

  const amount = trimFraction(parsed.whole, parsed.fraction);
  return `${parsed.negative && !/^0(?:\.0*)?$/.test(amount) ? '-' : ''}${amount} ${code}`;
}
