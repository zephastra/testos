"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { login as apiLogin, request, ApiError } from "@/lib/api";
import type { Role, Session } from "@/lib/types";
const STORAGE_KEY = "testos.session";
function sessionStore() {
  return window.sessionStorage.getItem("testos.bound")==="1" ? window.sessionStorage : window.localStorage;
}
interface AuthValue {
  session: Session | null; loading: boolean;
  signIn: (email: string, password: string, tenantId: string) => Promise<void>;
  signOut: () => Promise<void>;
  refreshIdentity: () => Promise<void>;
}
const AuthContext = createContext<AuthValue | null>(null);
export function Providers({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    async function restore() {
      try {
        const saved = sessionStore().getItem(STORAGE_KEY);
        if (!saved) return;
        const parsed = JSON.parse(saved) as Session;
        if (!parsed.access_token || new Date(parsed.expires_at).getTime() <= Date.now()) {
          sessionStore().removeItem(STORAGE_KEY); return;
        }
        const identity = await request<{ roles: Role[];user_id?:string }>("/auth/me", parsed.access_token);
        const profile=identity.user_id?await request<{display_name:string}>("/account",parsed.access_token):null;
        if (active) setSession({ ...parsed, roles: identity.roles,display_name:profile?.display_name??parsed.display_name });
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) sessionStore().removeItem(STORAGE_KEY);
      } finally { if (active) setLoading(false); }
    }
    void restore(); return () => { active = false; };
  }, []);
  const signIn = useCallback(async (email: string, password: string, tenantId: string) => {
    const next = await apiLogin(email, password, tenantId);
    sessionStore().setItem(STORAGE_KEY, JSON.stringify(next)); setSession(next);
  }, []);
  const signOut = useCallback(async () => {
    if (session) {try{await request("/auth/logout", session.access_token, { method: "POST" });}catch(e){if(!(e instanceof ApiError&&e.status===401))throw e;}}
    setSession(null); sessionStore().removeItem(STORAGE_KEY); window.location.assign("/login");
  }, [session]);
  const refreshIdentity=useCallback(async()=>{if(!session)return;const profile=await request<{display_name:string}>("/account",session.access_token);const next={...session,display_name:profile.display_name};setSession(next);sessionStore().setItem(STORAGE_KEY,JSON.stringify(next));},[session]);
  const value = useMemo(() => ({ session, loading, signIn, signOut,refreshIdentity }), [session, loading, signIn, signOut,refreshIdentity]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside Providers");
  return value;
}
export function hasRole(roles: Role[], allowed: Role[]): boolean { return roles.some(role => allowed.includes(role)); }
