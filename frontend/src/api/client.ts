import axios from "axios";
import { useAuth } from "../store/auth";
import type { TokenPair } from "./types";

export const api = axios.create({ baseURL: "/" });

api.interceptors.request.use((config) => {
  const token = useAuth.getState().accessToken;
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

// Transparent refresh on 401 (single retry).
let refreshing: Promise<string | null> | null = null;

async function doRefresh(): Promise<string | null> {
  const { refreshToken, setSession, logout } = useAuth.getState();
  if (!refreshToken) return null;
  try {
    const { data } = await axios.post<TokenPair>("/v1/auth/refresh", {
      refresh_token: refreshToken,
    });
    setSession(data);
    return data.access_token;
  } catch {
    logout();
    return null;
  }
}

api.interceptors.response.use(
  (r) => r,
  async (error) => {
    const original = error.config;
    if (error.response?.status === 401 && !original._retry) {
      original._retry = true;
      refreshing = refreshing ?? doRefresh();
      const token = await refreshing;
      refreshing = null;
      if (token) {
        original.headers.Authorization = `Bearer ${token}`;
        return api(original);
      }
    }
    return Promise.reject(error);
  }
);

export function apiError(e: unknown): string {
  if (axios.isAxiosError(e)) {
    return (e.response?.data as any)?.detail ?? e.message;
  }
  return String(e);
}
