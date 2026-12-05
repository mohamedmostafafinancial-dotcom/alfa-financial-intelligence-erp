/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  async rewrites() {
    const api = process.env.API_INTERNAL_URL || "http://localhost:8000";
    return [{ source: "/backend/:path*", destination: `${api}/api/:path*` }];
  },
};
module.exports = nextConfig;
