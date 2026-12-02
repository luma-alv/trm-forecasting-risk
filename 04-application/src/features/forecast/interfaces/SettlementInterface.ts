export type SettlementRequest = {
  operation: string;
  usd_amount: number | null;
  window_days: number;
};

export type SettlementDay = {
  horizon: number;
  date: string;
  p_best: number;
  expected_trm: number;
  expected_cop: number;
  cop_low: number;
  cop_high: number;
  expected_gain_cop: number;
  gain_low_cop: number;
  gain_high_cop: number;
  p_gain: number;
};

// main interface
export default interface SettlementInterface {
  operation: string;
  usd_amount: number;
  window_days: number;
  origin: string;
  origin_trm: number;
  min_edge: number;
  recommended_horizon: number;
  recommended_date: string;
  max_expected_gain_cop: number;
  days: SettlementDay[];
}
