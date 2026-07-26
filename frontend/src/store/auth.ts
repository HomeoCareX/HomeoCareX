import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { TokenPair, User } from "../api/types";

interface AuthState {
  accessToken: string | null;
  refreshToken: string | null;
  user: User | null;
  avatarVersion: number;
  setSession: (t: TokenPair) => void;
  logout: () => void;
  bumpAvatarVersion: () => void;
}

export const useAuth = create<AuthState>()(
  persist(
    (set) => ({
      accessToken: null,
      refreshToken: null,
      user: null,
      avatarVersion: 0,
      setSession: (t) =>
        set({ accessToken: t.access_token, refreshToken: t.refresh_token, user: t.user }),
      logout: () => set({ accessToken: null, refreshToken: null, user: null }),
      bumpAvatarVersion: () => set((s) => ({ avatarVersion: s.avatarVersion + 1 })),
    }),
    {
      name: "homeoclinic-auth",
      partialize: (s) => ({ accessToken: s.accessToken, refreshToken: s.refreshToken, user: s.user }),
    }
  )
);
