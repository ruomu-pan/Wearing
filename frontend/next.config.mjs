/** @type {import('next').NextConfig} */
const isCloudflareWorker = process.env.CLOUDFLARE_WORKER === "1";

const nextConfig = {
  output: isCloudflareWorker ? "export" : "standalone",
  distDir: process.env.NEXT_DIST_DIR || ".next",
  images: {
    unoptimized: true,
  },
  async rewrites() {
    if (isCloudflareWorker) return [];
    return [
      {
        source: "/api/:path*",
        destination: "http://127.0.0.1:8000/api/:path*",
      },
      {
        source: "/uploads/:path*",
        destination: "http://127.0.0.1:8000/uploads/:path*",
      },
    ];
  },
};

export default nextConfig;
