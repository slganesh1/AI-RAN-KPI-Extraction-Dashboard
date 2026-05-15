import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { User } from "../types";

interface AuthState {
  token: string | null;
  user: User | null;
  isAuthenticated: boolean;
  setAuth: (token: string, user: User) => void;
  logout: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      token: null,
      user: null,
      isAuthenticated: false,
      setAuth: (token, user) => {
        localStorage.setItem("ran_token", token);
        set({ token, user, isAuthenticated: true });
      },
      logout: () => {
        localStorage.removeItem("ran_token");
        set({ token: null, user: null, isAuthenticated: false });
      },
    }),
    {
      name: "ran-auth",
      onRehydrateStorage: () => (state) => {
        // Re-sync "ran_token" after Zustand rehydrates from localStorage
        // (setAuth side-effect doesn't run on rehydration)
        if (state?.token) {
          localStorage.setItem("ran_token", state.token);
        }
      },
    }
  )
);
