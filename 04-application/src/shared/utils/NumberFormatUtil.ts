// constants
const LOCALE = 'es-CO';

// main class
export default class NumberFormatUtil {
  // public static methods
  public static formatCop(value: number): string {
    // formats 349023890.4 to $ 349.023.890
    return new Intl.NumberFormat(LOCALE, {
      style: 'currency',
      currency: 'COP',
      maximumFractionDigits: 0,
    }).format(value);
  }

  public static formatCopMillions(value: number): string {
    // formats 22373850 to $ 22,4 M (chart axes and tight spaces)
    const millions = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 1 }).format(
      value / 1_000_000,
    );
    return `$ ${millions} M`;
  }

  public static formatSignedCopMillions(value: number): string {
    // formats -22373850 to −$ 22,4 M and 21499600 to +$ 21,5 M (gains and losses)
    const sign = value >= 0 ? '+' : '−';
    return `${sign}${NumberFormatUtil.formatCopMillions(Math.abs(value))}`;
  }

  public static formatSignedCopCompact(value: number): string {
    // millions from a million on (+$ 1,1 M), whole pesos below it (−$ 12.042), never "$ 0 M"
    if (Math.abs(value) >= 1_000_000) {
      return NumberFormatUtil.formatSignedCopMillions(value);
    }
    const sign = value >= 0 ? '+' : '−';
    return `${sign}${NumberFormatUtil.formatCop(Math.abs(value))}`;
  }

  public static formatTrm(value: number): string {
    // formats 3490.6 to 3.490,60 (COP per USD, two decimals as the official TRM)
    return new Intl.NumberFormat(LOCALE, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value);
  }

  public static formatUsd(value: number): string {
    // formats 100000 to US$ 100.000
    return new Intl.NumberFormat(LOCALE, {
      style: 'currency',
      currency: 'USD',
      currencyDisplay: 'code',
      maximumFractionDigits: 0,
    }).format(value);
  }

  public static formatProbability(value: number): string {
    // formats a probability from 0.166 to 17 %
    return new Intl.NumberFormat(LOCALE, { style: 'percent', maximumFractionDigits: 0 }).format(
      value,
    );
  }

  public static formatPercent(value: number): string {
    // formats a number already in percent, from 5.47 to 5,5 %
    return `${new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 1 }).format(value)} %`;
  }

  public static formatNumber(value: number, decimals: number): string {
    return new Intl.NumberFormat(LOCALE, { maximumFractionDigits: decimals }).format(value);
  }
}
