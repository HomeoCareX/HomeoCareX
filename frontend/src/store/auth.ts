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

/** Keep tabs on the same origin honest about who is signed in.
 *
 * The session lives under one localStorage key, so signing in as someone else
 * in a second tab repoints every other tab's requests at the new token while
 * they still render the old person's name and navigation. Reload on change so a
 * tab never shows one identity while acting as another. (To use two roles at
 * once, use two different browsers — they have separate storage.) */
if (typeof window !== "undefined") {
  window.addEventListener("storage", (e) => {
    if (e.key !== "homeoclinic-auth") return;
    const incoming = e.newValue ? JSON.parse(e.newValue)?.state?.user?.id ?? null : null;
    if (incoming !== useAuth.getState().user?.id) window.location.reload();
  });
}
