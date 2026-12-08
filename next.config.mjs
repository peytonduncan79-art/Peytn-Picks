const apiBase = (process.env.PEYTNPICKS_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');

const nextConfig = {
  async rewrites() {
    return [{ source: '/api/:path*', destination: `${apiBase}/:path*` }];
  },
};

export default nextConfig;
