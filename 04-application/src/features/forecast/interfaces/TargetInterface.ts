export type TargetRequest = {
  operation: string;
  usd_amount: number | null;
  target_trm: number | null;
  window_days: number;
};

export type TargetDay = {
  horizon: number;
  date: string;
  // chance that the target has been reached by the end of this day
  p_reached_by: number;
};

// main interface
export default interface TargetInterface {
  operation: string;
  usd_amount: number;
  target_trm: number;
  window_days: number;
  origin_trm: number;
  p_reach: number;
  days: TargetDay[];
  // COP against settling now at today's TRM (positive is better for the client)
  expected_gain_cop: number;
  gain_low_cop: number;
  gain_high_cop: number;
  p_gain: number;
}
