// internal application code imports
import type ForecastInterface from '@/features/forecast/interfaces/ForecastInterface.js';
import type SettlementInterface from '@/features/forecast/interfaces/SettlementInterface.js';
import type { SettlementRequest } from '@/features/forecast/interfaces/SettlementInterface.js';
import type TargetInterface from '@/features/forecast/interfaces/TargetInterface.js';
import type { TargetRequest } from '@/features/forecast/interfaces/TargetInterface.js';
import BaseService from '@/shared/services/BaseService.js';

// main class
export default class ForecastService extends BaseService {
  // private static attributes
  private static API_URL: string = 'forecast';
  private static SETTLEMENT_URL: string = 'settlement';
  private static TARGET_URL: string = 'target';

  // public static methods
  public static getLatest(): Promise<ForecastInterface> {
    return super.axiosInstance
      .get(ForecastService.API_URL)
      .then((response) => response.data.data.forecast);
  }

  public static getSettlement(payload: SettlementRequest): Promise<SettlementInterface> {
    return super.axiosInstance
      .get(ForecastService.SETTLEMENT_URL, { params: payload })
      .then((response) => response.data.data.settlement);
  }

  public static getTarget(payload: TargetRequest): Promise<TargetInterface> {
    return super.axiosInstance
      .get(ForecastService.TARGET_URL, { params: payload })
      .then((response) => response.data.data.target);
  }
}
