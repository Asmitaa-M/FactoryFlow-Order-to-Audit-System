import type { NextConfig } from "next";

// The browser only ever talks to this server; /api is forwarded to FastAPI, so the
// httpOnly session cookie stays same-origin. BACKEND_URL is read at build time.
const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  output: "standalone",
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
};
export default config;
