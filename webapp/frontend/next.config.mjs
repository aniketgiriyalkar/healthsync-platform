/** @type {import('next').NextConfig} */
const nextConfig = {
  async rewrites() {
    // Proxy API calls to FastAPI so the browser only talks to :3000
    return [
      {
        source: "/api/:path*",
        destination:
          (process.env.API_URL || "http://localhost:8000") + "/api/:path*",
      },
    ];
  },
};

export default nextConfig;
