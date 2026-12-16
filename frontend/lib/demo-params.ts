// Build-time only: which detail pages to pre-render for the static demo.
import { readFileSync } from "node:fs";
import { join } from "node:path";

export function demoParams(route: "benchmarks" | "runs" | "executions" | "evaluations"): { id: string }[] {
  if (process.env.NEXT_PUBLIC_DEMO !== "1") return [];
  const index = JSON.parse(readFileSync(join(process.cwd(), "public", "demo", "index.json"), "utf8")) as Record<string, string[]>;
  return index[route].map((id) => ({ id }));
}
