import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  reactStrictMode: true,
  webpack(config) {
    config.resolve.modules.push(require("node:path").resolve(process.cwd(), "node_modules"));
    return config;
  },
  async rewrites() {
    const upstream = process.env.TESTOS_API_UPSTREAM;
    return upstream ? [{ source: "/api/:path*", destination: `${upstream}/:path*` }] : [];
  },
};

export default nextConfig;
