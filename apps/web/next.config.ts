import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Live run state is authenticated and changes during a review.
  // Caching the page would show a stale diff after approval.
  cacheComponents: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
