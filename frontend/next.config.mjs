/** Next configuration type hint. */
const nextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  output: 'standalone',
  experimental: { cpus: 2, proxyClientMaxBodySize: '510mb' },
  async rewrites() {
    const apiUrl = process.env.SIGNALDESK_API_URL || 'http://127.0.0.1:8188';
    return [{ source: '/api/:path*', destination: `${apiUrl}/api/:path*` }];
  },
};

export default nextConfig;
