import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  // 公网隧道访问（如 cpolar）时，HMR WebSocket 需指向隧道公网端口
  const hmrPort = env.VITE_HMR_CLIENT_PORT ? Number(env.VITE_HMR_CLIENT_PORT) : undefined
  const hmrProtocol = env.VITE_HMR_PROTOCOL || 'ws'
  const publicHost = env.VITE_PUBLIC_HOST || ''

  return {
    plugins: [vue()],
    server: {
      // 允许局域网 / 隧道反向代理访问（不要只监听 localhost）
      host: '0.0.0.0',
      port: 5173,
      strictPort: true,
      // Vite 6 默认拦截未知 Host 头；放行 cpolar 公网域名
      allowedHosts: [
        '69c53676.r77.cpolar.top',
        '.cpolar.top',
        '.cpolar.cn',
        '.vip.cpolar.cn',
      ],
      hmr: hmrPort
        ? {
            protocol: hmrProtocol,
            clientPort: hmrPort,
            ...(publicHost ? { host: publicHost } : {}),
          }
        : undefined,
      proxy: {
        '/api': {
          target: 'http://127.0.0.1:8000',
          changeOrigin: true,
        },
      },
    },
  }
})
