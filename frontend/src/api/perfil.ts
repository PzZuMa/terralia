import client from "@/api/client";
import type { Asiento, User } from "@/types";

export async function actualizarPerfil(fullName: string): Promise<User> {
  const { data } = await client.patch<User>("/auth/me", {
    full_name: fullName,
  });
  return data;
}

export async function cambiarPassword(
  currentPassword: string,
  newPassword: string,
): Promise<void> {
  await client.post("/auth/me/password", {
    current_password: currentPassword,
    new_password: newPassword,
  });
}

export async function obtenerMiAsiento(): Promise<Asiento> {
  const { data } = await client.get<Asiento>("/asientos/me");
  return data;
}
