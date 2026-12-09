export type RolChat = "user" | "assistant";

export interface MensajeChat {
  role: RolChat;
  content: string;
}

export interface RespuestaChat {
  ok: boolean;
  respuesta: string;
  modelo: string;
}
