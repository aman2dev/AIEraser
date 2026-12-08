export const API_URL = (
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"
).replace(/\/$/, "");

export type JobStatus = "queued" | "running" | "done" | "error";

export type Job = {
  id: string;
  status: JobStatus;
  progress: number;
  message: string;
  error: string | null;
  output_name: string | null;
  meta?: Record<string, unknown>;
  created_at?: number;
  finished_at?: number | null;
};
