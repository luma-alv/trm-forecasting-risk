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
  // indicative forward for that day; null when the batch could not compute it
  forward_trm: number | null;
  forward_cop: number | null;
  // share of scenarios where waiting unhedged ends better than the forward
  p_beats_forward: number | null;
};

// one way to settle the whole amount, against settling at today's TRM (positive: better for the client)
export type SettlementStrategy = {
  // day_1, split, wait or forward
  key: string;
  horizon: number;
  expected_cop: number;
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
  strategies: SettlementStrategy[];
}
