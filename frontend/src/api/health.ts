import client from "@/api/client";
import type { HealthStatus, ReadinessStatus } from "@/types";

export async function getHealth(): Promise<HealthStatus> {
  const { data } = await client.get<HealthStatus>("/health");
  return data;
}

export async function getReadiness(): Promise<ReadinessStatus> {
  const { data } = await client.get<ReadinessStatus>("/health/ready");
  return data;
}
