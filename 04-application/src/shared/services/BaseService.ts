// external libraries imports
import axios from 'axios';

export type ApiErrorResponse = {
  detail?: unknown;
};

// main class
export default class BaseService {
  // public static attributes
  public static BASE_API_URL: string = `${import.meta.env.VITE_API_URL ?? '/api/'}`;
  public static axiosInstance = BaseService.createAxiosInstance();

  // private static methods
  private static createAxiosInstance() {
    // no login: the API is public and read-only, so there are no auth interceptors (unlike Labsoft)
    return axios.create({
      baseURL: BaseService.BASE_API_URL,
      headers: {
        'Content-Type': 'application/json',
      },
    });
  }

  // public static methods
  public static getApiErrorMessage(error: unknown, fallbackMessage = 'Ocurrió un error.'): string {
    if (!axios.isAxiosError(error)) {
      return fallbackMessage;
    }

    if (error.code === 'ERR_NETWORK' || error.message === 'Network Error') {
      return 'El servidor no está disponible en este momento. Por favor, intenta más tarde.';
    }

    // the API writes its own messages in Spanish; FastAPI validation errors come as a list
    const detail = (error.response?.data as ApiErrorResponse | undefined)?.detail;
    return typeof detail === 'string' ? detail : fallbackMessage;
  }
}
