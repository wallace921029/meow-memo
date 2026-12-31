import { useAbortableLoad } from "@/hooks/use-abortable-load";
import {
  useCallback,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { api, clearAuthTokens, getAccessToken, setAuthTokens } from "@/lib/api";
import { forgetConversation } from "@/lib/wiki-conversation";
import type { AuthTokenResponse, User, UserProfile } from "@/types/api";
import { AuthContext } from "./auth-context";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(() => !!getAccessToken());

  const refreshMe = useCallback(async (signal?: AbortSignal) => {
    if (!getAccessToken()) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const res = await api.get<User>("/auth/me", { signal });
      setUser(res.data);
    } catch {
      if (signal?.aborted) return;
      clearAuthTokens();
      setUser(null);
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useAbortableLoad(refreshMe, loading);

  const login = useCallback(async (identifier: string, password: string) => {
    const res = await api.post<AuthTokenResponse>("/auth/login", { identifier, password });
    setAuthTokens(res.data.access_token, res.data.refresh_token);
    setUser(res.data.user);
  }, []);

  const register = useCallback(async (email: string, password: string, inviteCode?: string) => {
    const payload: { email: string; password: string; invite_code?: string } = {
      email,
      password,
    };
    if (inviteCode && inviteCode.trim()) {
      payload.invite_code = inviteCode.trim();
    }
    const res = await api.post<AuthTokenResponse>("/auth/register", payload);
    setAuthTokens(res.data.access_token, res.data.refresh_token);
    setUser(res.data.user);
  }, []);

  const updateProfile = useCallback(async (profile: UserProfile) => {
    const { data } = await api.put<User>("/auth/me", profile);
    setUser((current) => current?.id === data.id ? data : current);
  }, []);

  const logout = useCallback(() => {
    clearAuthTokens();
    forgetConversation();
    setUser(null);
  }, []);

  const value = useMemo(
    () => ({ user, loading, login, register, logout, refreshMe, updateProfile }),
    [user, loading, login, register, logout, refreshMe, updateProfile],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
