export type TrmPoint = {
  date: string;
  trm: number;
};

export type ForecastDay = {
  horizon: number;
  date: string;
  // share of the simulated scenarios above today's TRM
  p_up: number;
  q05: number;
  q25: number;
  q50: number;
  q75: number;
  q95: number;
};

export type TrmSummary = {
  change_pct: number;
  volatility_annual_pct: number;
  volatility_percentile: number;
};

export type DriverSummary = {
  series_id: string;
  date: string;
  value: number;
  change: number;
  change_unit: string;
  correlation: number | null;
  correlation_days: number;
};

export type ForwardInfo = {
  // ok, missing_key or error
  status: string;
  cop_rate_pct?: number;
  cop_rate_date?: string;
  usd_rate_pct?: number;
  usd_rate_date?: string;
  // one forward rate per settlement day
  levels?: number[];
};

// main interface
export default interface ForecastInterface {
  generated_at: string;
  model: string;
  origin: string;
  origin_trm: number;
  n_paths: number;
  history: TrmPoint[];
  days: ForecastDay[];
  // a few simulated TRM paths (one value per settlement day) to draw
  sample_paths: number[][];
  trm_summary: TrmSummary;
  forward: ForwardInfo;
  drivers_status: string;
  drivers: DriverSummary[];
}
