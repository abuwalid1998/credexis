import { createContext, type ReactNode, useContext, useEffect, useState } from "react";
import { api, getToken, setToken } from "./api";

export type User = {
  id: number; email: string; full_name: string; roles: string[]; role_labels: string[];
  branch?: string; department?: string; must_change_password: boolean;
};

type Ctx = { user: User | null; ready: boolean; login: (email: string, password: string) => Promise<void>; logout: () => void; refresh: () => Promise<void>; has: (...roles: string[]) => boolean };
const AuthContext = createContext<Ctx>(null as unknown as Ctx);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const refresh = async () => {
    if (!getToken()) { setUser(null); return; }
    try { setUser(await api<User>("/auth/me")); } catch { setUser(null); }
  };
  useEffect(() => { refresh().finally(() => setReady(true)); }, []);
  const login = async (email: string, password: string) => {
    const r = await api<{ access_token: string; user: User }>("/auth/login", { body: { email, password } });
    setToken(r.access_token);
    setUser(r.user);
  };
  const logout = () => { setToken(null); setUser(null); window.location.href = "/login"; };
  const has = (...roles: string[]) => !!user && roles.some((r) => user.roles.includes(r));
  return <AuthContext.Provider value={{ user, ready, login, logout, refresh, has }}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
