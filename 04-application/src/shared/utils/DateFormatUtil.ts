// main class
export default class DateFormatUtil {
  // private static methods
  private static parseDate(iso: string): Date {
    // a plain YYYY-MM-DD is parsed as a local date; new Date() would read it as UTC midnight
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
    if (match) {
      return new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
    }

    return new Date(iso);
  }

  private static format(iso: string, options: Intl.DateTimeFormatOptions): string {
    const date = DateFormatUtil.parseDate(iso);
    if (Number.isNaN(date.getTime())) {
      return '';
    }

    return new Intl.DateTimeFormat('es-CO', options).format(date);
  }

  // public static methods
  public static formatDate(iso: string): string {
    // formats a date from 2026-12-03 to 3 de diciembre de 2026
    return DateFormatUtil.format(iso, { day: 'numeric', month: 'long', year: 'numeric' });
  }

  public static formatDateTime(iso: string): string {
    // formats a datetime from 2026-12-02T04:33:00+00:00 to 1/12/2026, 23:33 (local time)
    return DateFormatUtil.format(iso, {
      day: 'numeric',
      month: 'numeric',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    });
  }

  public static formatDay(iso: string): string {
    // formats a date from 2026-12-03 to jue, 3 dic
    return DateFormatUtil.format(iso, { weekday: 'short', day: 'numeric', month: 'short' });
  }

  public static formatShortDate(iso: string): string {
    // formats a date from 2026-12-03 to 3 dic
    return DateFormatUtil.format(iso, { day: 'numeric', month: 'short' });
  }

  public static weekStart(iso: string): string {
    // the Monday of the week of a YYYY-MM-DD date, as YYYY-MM-DD (local parts, not toISOString)
    const date = DateFormatUtil.parseDate(iso);
    date.setDate(date.getDate() - ((date.getDay() + 6) % 7));
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');

    return `${date.getFullYear()}-${month}-${day}`;
  }
}
