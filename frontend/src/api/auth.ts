import client from "@/api/client";
import type { AuthTokens, User } from "@/types";

export async function login(email: string, password: string): Promise<AuthTokens> {
  const { data } = await client.post<AuthTokens>("/auth/login", { email, password });
  return data;
}

export async function loginConCodigo(codigo: string): Promise<AuthTokens> {
  const { data } = await client.post<AuthTokens>("/auth/login-codigo", { codigo });
  return data;
}

export async function getMe(): Promise<User> {
  const { data } = await client.get<User>("/auth/me");
  return data;
}

export async function logout(): Promise<void> {
  await client.post("/auth/logout");
}
