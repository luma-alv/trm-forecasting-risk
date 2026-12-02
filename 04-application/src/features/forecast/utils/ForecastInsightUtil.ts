// internal application code imports
import { getDriverLabel } from '@/features/forecast/enums/driverEnum.js';
import type {
  DriverSummary,
  TrmSummary,
} from '@/features/forecast/interfaces/ForecastInterface.js';
import NumberFormatUtil from '@/shared/utils/NumberFormatUtil.js';

// up/down: the indicator rose or fell (green or red); alert: unusual risk; neutral: nothing new
export type InsightTone = 'up' | 'down' | 'alert' | 'neutral';

export type Insight = {
  icon: string;
  title: string;
  value: string;
  tone: InsightTone;
  note: string;
};

// constants
// weaker historical relations are not shown: they would be noise presented as a reason
const MIN_ABS_CORRELATION = 0.15;
const HIGH_VOLATILITY_PERCENTILE = 80;
const LOW_VOLATILITY_PERCENTILE = 20;
const MAX_DRIVER_INSIGHTS = 4;

// main class
export default class ForecastInsightUtil {
  // private static methods
  private static signed(value: string, change: number): string {
    return `${change >= 0 ? '+' : '−'}${value}`;
  }

  private static formatChange(driver: DriverSummary): string {
    const size = Math.abs(driver.change);
    const value =
      driver.change_unit === 'pct'
        ? NumberFormatUtil.formatPercent(size)
        : `${NumberFormatUtil.formatNumber(size, 2)} pts`;
    return ForecastInsightUtil.signed(value, driver.change);
  }

  // public static methods
  public static trmInsights(summary: TrmSummary): Insight[] {
    const rose = summary.change_pct >= 0;
    const volatility = NumberFormatUtil.formatPercent(summary.volatility_annual_pct);
    const percentile = NumberFormatUtil.formatNumber(summary.volatility_percentile, 0);

    let volatilityNote = 'Normal para el dólar';
    let volatilityTone: InsightTone = 'neutral';
    if (summary.volatility_percentile >= HIGH_VOLATILITY_PERCENTILE) {
      volatilityNote = `Más alta que el ${percentile} % de los días desde 2007`;
      volatilityTone = 'alert';
    } else if (summary.volatility_percentile <= LOW_VOLATILITY_PERCENTILE) {
      volatilityNote = 'Más baja de lo normal';
    }

    return [
      {
        icon: rose ? 'fa-arrow-trend-up' : 'fa-arrow-trend-down',
        title: 'TRM, últimas 2 semanas',
        value: ForecastInsightUtil.signed(
          NumberFormatUtil.formatPercent(Math.abs(summary.change_pct)),
          summary.change_pct,
        ),
        tone: rose ? 'up' : 'down',
        note: rose ? 'El dólar está más caro' : 'El dólar está más barato',
      },
      {
        icon: 'fa-wave-square',
        title: 'Volatilidad del dólar',
        value: `${volatility} anual`,
        tone: volatilityTone,
        note: volatilityNote,
      },
    ];
  }

  public static driverInsights(drivers: DriverSummary[]): Insight[] {
    // strongest historical relations first
    return drivers
      .filter(
        (driver) =>
          driver.correlation !== null && Math.abs(driver.correlation) >= MIN_ABS_CORRELATION,
      )
      .sort((a, b) => Math.abs(b.correlation ?? 0) - Math.abs(a.correlation ?? 0))
      .slice(0, MAX_DRIVER_INSIGHTS)
      .map((driver) => {
        const rose = driver.change >= 0;
        // the TRM has tended to move with (positive correlation) or against the indicator
        const pushesUp = rose === (driver.correlation ?? 0) > 0;
        return {
          icon: rose ? 'fa-arrow-up' : 'fa-arrow-down',
          title: getDriverLabel(driver.series_id),
          value: ForecastInsightUtil.formatChange(driver),
          tone: rose ? 'up' : 'down',
          note: pushesUp ? 'Presiona el dólar al alza' : 'Presiona el dólar a la baja',
        };
      });
  }
}
