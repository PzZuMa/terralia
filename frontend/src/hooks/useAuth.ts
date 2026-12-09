import { useCallback } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import {
  getMe,
  login as apiLogin,
  loginConCodigo as apiLoginConCodigo,
  logout as apiLogout,
} from "@/api/auth";
import { clearAccessToken, getAccessToken, setAccessToken } from "@/api/client";
import type { AuthTokens, User } from "@/types";

export function useAuth() {
  const queryClient = useQueryClient();

  const { data: user = null, isLoading } = useQuery<User | null>({
    queryKey: ["auth", "me"],
    queryFn: async () => {
      if (!getAccessToken()) {
        return null;
      }
      try {
        return await getMe();
      } catch {
        clearAccessToken();
        return null;
      }
    },
    retry: false,
    staleTime: 5 * 60 * 1000,
  });

  const completarLogin = useCallback(
    async (tokens: AuthTokens) => {
      setAccessToken(tokens.access_token);
      const currentUser = await getMe();
      queryClient.setQueryData(["auth", "me"], currentUser);
      return currentUser;
    },
    [queryClient],
  );

  const login = useCallback(
    async (email: string, password: string) => {
      return completarLogin(await apiLogin(email, password));
    },
    [completarLogin],
  );

  const loginConCodigo = useCallback(
    async (codigo: string) => {
      return completarLogin(await apiLoginConCodigo(codigo));
    },
    [completarLogin],
  );

  const logout = useCallback(async () => {
    try {
      await apiLogout();
    } catch {
      // La cookie puede haber caducado; el estado local se limpia igualmente.
    }
    clearAccessToken();
    queryClient.setQueryData(["auth", "me"], null);
    queryClient.clear();
  }, [queryClient]);

  return {
    user,
    isAuthenticated: Boolean(user),
    isLoading,
    login,
    loginConCodigo,
    logout,
  };
}
