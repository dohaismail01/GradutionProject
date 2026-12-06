import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { LoginRequest, RegisterRequest, User } from "../api";
import { AUTH_EXPIRED, call, errorMessage } from "../lib/call";

type Auth = {
  /** undefined = still checking, null = logged out */
  user: User | null | undefined;
  /** set when the server could not be reached at start */
  bootError: string | null;
  login: (body: LoginRequest) => Promise<void>;
  register: (body: RegisterRequest) => Promise<void>;
  logout: () => Promise<void>;
};

const Ctx = createContext<Auth | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const [bootError, setBootError] = useState<string | null>(null);

  useEffect(() => {
    call<User>("/auth/me")
      .then(setUser)
      .catch((e) => {
        setUser(null);
        if (e instanceof TypeError) setBootError(errorMessage(e));
      });
  }, []);

  useEffect(() => {
    const expired = () => setUser(null);
    window.addEventListener(AUTH_EXPIRED, expired);
    return () => window.removeEventListener(AUTH_EXPIRED, expired);
  }, []);

  const login = useCallback(async (body: LoginRequest) => {
    setUser(await call<User>("/auth/login", { body }));
    setBootError(null);
  }, []);
  const register = useCallback(async (body: RegisterRequest) => {
    setUser(await call<User>("/auth/register", { body }));
    setBootError(null);
  }, []);
  const logout = useCallback(async () => {
    try {
      await call("/auth/logout", { method: "POST", body: {} });
    } finally {
      setUser(null);
    }
  }, []);

  const value = useMemo(() => ({ user, bootError, login, register, logout }), [user, bootError, login, register, logout]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth must be used inside AuthProvider");
  return v;
}
