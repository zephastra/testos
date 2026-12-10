import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  reactStrictMode: true,
  async rewrites() {
    const upstream = process.env.TESTOS_API_UPSTREAM;
    return upstream ? [{ source: "/api/:path*", destination: `${upstream}/:path*` }] : [];
  },
};

export default nextConfig;
