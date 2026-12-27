/** @type {import('next').NextConfig} */
const backend = process.env.BACKEND_BASE_URL || "http://127.0.0.1:8000";

const nextConfig = {
  async rewrites() {
    return [
      {
        source: "/bff/:path*",
        destination: `${backend}/:path*`,
      },
    ];
  },
};

export default nextConfig;
