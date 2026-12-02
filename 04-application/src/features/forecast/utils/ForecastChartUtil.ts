// external libraries imports
import type { Chart, ChartType, Plugin } from 'chart.js';

// internal application code imports
import type { ForecastDay, TrmPoint } from '@/features/forecast/interfaces/ForecastInterface.js';
import DateFormatUtil from '@/shared/utils/DateFormatUtil.js';
import NumberFormatUtil from '@/shared/utils/NumberFormatUtil.js';

export type Candle = {
  label: string;
  low: number;
  high: number;
  bodyLow: number;
  bodyHigh: number;
  // true or false for a past week (closed above or below its open); null for a forecast day,
  // which is split at today's TRM instead
  rising: boolean | null;
  details: string[];
};

export type Range = [number, number] | null;

// constants
// green: the dollar goes up (or the client gains); red: it goes down (or the client loses)
export const COLOR_UP = '#16a34a';
export const COLOR_DOWN = '#dc2626';
export const COLOR_UP_FILL = 'rgba(22, 163, 74, 0.35)';
export const COLOR_DOWN_FILL = 'rgba(220, 38, 38, 0.35)';
export const COLOR_UP_LINE = 'rgba(22, 163, 74, 0.45)';
export const COLOR_DOWN_LINE = 'rgba(220, 38, 38, 0.45)';
export const COLOR_DARK = '#0f172a';
export const COLOR_GREY = '#64748b';
export const COLOR_LIGHT = '#cbd5e1';

// main class
export default class ForecastChartUtil {
  // private static methods
  private static yPixel(chart: { scales: Chart['scales'] }, value: number): number | null {
    const scale = chart.scales.y;
    return scale ? scale.getPixelForValue(value) : null;
  }

  // public static methods
  // the axis keeps "Día 3" of a "Día 3 · jue, 3 de dic" label; the tooltip keeps the full label
  public static shortDayTick(label: string): string {
    return label.split(' · ')[0] ?? label;
  }

  public static above(range: [number, number], cut: number): Range {
    // the part of a range above the cut (null when the range is all below it)
    return range[1] > cut ? [Math.max(range[0], cut), range[1]] : null;
  }

  public static below(range: [number, number], cut: number): Range {
    // the part of a range below the cut (null when the range is all above it)
    return range[0] < cut ? [range[0], Math.min(range[1], cut)] : null;
  }

  public static referenceLine<T extends ChartType>(
    id: string,
    value: number,
    label: string,
  ): Plugin<T> {
    // dashed horizontal line across the plot (today's TRM, or zero gain)
    return {
      id,
      afterDatasetsDraw(chart) {
        const y = ForecastChartUtil.yPixel(chart, value);
        if (y === null) {
          return;
        }
        const { ctx, chartArea } = chart;
        ctx.save();
        ctx.strokeStyle = COLOR_DARK;
        ctx.fillStyle = COLOR_DARK;
        ctx.lineWidth = 1.5;
        ctx.setLineDash([6, 4]);
        ctx.beginPath();
        ctx.moveTo(chartArea.left, y);
        ctx.lineTo(chartArea.right, y);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.font = '600 12px system-ui, sans-serif';
        ctx.fillText(label, chartArea.left + 6, y - 6);
        ctx.restore();
      },
    };
  }

  public static markers(id: string, values: number[]): Plugin<'bar'> {
    // one dark dot per category (the expected value)
    return {
      id,
      afterDatasetsDraw(chart) {
        const xScale = chart.scales.x;
        if (!xScale) {
          return;
        }
        const { ctx } = chart;
        ctx.save();
        ctx.fillStyle = COLOR_DARK;
        values.forEach((value, index) => {
          const y = ForecastChartUtil.yPixel(chart, value);
          if (y === null) {
            return;
          }
          ctx.beginPath();
          ctx.arc(xScale.getPixelForValue(index), y, 4, 0, 2 * Math.PI);
          ctx.fill();
        });
        ctx.restore();
      },
    };
  }

  public static historyCandles(history: TrmPoint[], weeks: number): Candle[] {
    // one candle per calendar week: open is the first business day, close the last
    const byWeek = new Map<string, number[]>();
    for (const point of history) {
      const week = DateFormatUtil.weekStart(point.date);
      byWeek.set(week, [...(byWeek.get(week) ?? []), point.trm]);
    }

    return [...byWeek.entries()].slice(-weeks).map(([week, values]) => {
      const open = values[0] ?? 0;
      const close = values[values.length - 1] ?? 0;
      const low = Math.min(...values);
      const high = Math.max(...values);
      return {
        label: `Sem. ${DateFormatUtil.formatShortDate(week)}`,
        low,
        high,
        bodyLow: Math.min(open, close),
        bodyHigh: Math.max(open, close),
        rising: close >= open,
        details: [
          `Abrió: ${NumberFormatUtil.formatTrm(open)}`,
          `Cerró: ${NumberFormatUtil.formatTrm(close)}`,
          `Mínimo: ${NumberFormatUtil.formatTrm(low)} · Máximo: ${NumberFormatUtil.formatTrm(high)}`,
        ],
      };
    });
  }

  public static forecastCandles(days: ForecastDay[]): Candle[] {
    // box: half of the scenarios (25 % to 75 %); line: 9 of 10 scenarios (5 % to 95 %)
    return days.map((day) => ({
      label: `Día ${day.horizon} · ${DateFormatUtil.formatDay(day.date)}`,
      low: day.q05,
      high: day.q95,
      bodyLow: day.q25,
      bodyHigh: day.q75,
      rising: null,
      details: [
        `Sube en ${NumberFormatUtil.formatProbability(day.p_up)} de los escenarios`,
        `1 de cada 2 escenarios: ${NumberFormatUtil.formatTrm(day.q25)} – ${NumberFormatUtil.formatTrm(day.q75)}`,
        `9 de cada 10 escenarios: ${NumberFormatUtil.formatTrm(day.q05)} – ${NumberFormatUtil.formatTrm(day.q95)}`,
      ],
    }));
  }
}
