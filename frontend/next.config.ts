import type { NextConfig } from "next";

// NEXT_PUBLIC_DEMO=1 produces the static, read-only public demo in out/ (see docs/DEMO.md).
const demo = process.env.NEXT_PUBLIC_DEMO === "1";

const nextConfig: NextConfig = demo
  ? { output: "export", trailingSlash: true, basePath: process.env.NEXT_PUBLIC_BASE_PATH || undefined }
  : {};

export default nextConfig;
