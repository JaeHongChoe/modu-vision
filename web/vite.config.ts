import { loadEnv, type ProxyOptions } from 'vite';
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

/**
 * 개발용 배선 (로그인이 생기기 전까지만): /api 를 백엔드로 넘기면서, 프로세스 토큰을
 * 프록시(서버 쪽)에서 헤더로 붙인다. 토큰은 VITE_ 접두어가 없는 환경 변수라서 브라우저 번들에 들어가지 않고,
 * 사진 <img> 요청도 같은 프록시를 지나므로 토큰 없이 그려진다.
 *   MV_BACKEND_URL    백엔드 주소 (기본 http://127.0.0.1:8765)
 *   MV_BACKEND_TOKEN  백엔드의 VISION_AI_STUDIO_API_TOKEN 과 같은 값
 * 실제 세션 로그인(사용자별 권한)은 이 프록시를 대체할 다음 작업이다. 운영 서버에는 쓰지 않는다.
 */
function backendProxy(env: Record<string, string>): Record<string, ProxyOptions> {
  const token = env.MV_BACKEND_TOKEN ?? '';
  return {
    '/api': {
      target: env.MV_BACKEND_URL || 'http://127.0.0.1:8765',
      changeOrigin: true,
      // 프록시가 백엔드로 보내는 요청에만 붙는다. 브라우저에는 가지 않는다.
      ...(token ? { headers: { 'X-Vision-Token': token } } : {}),
    },
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', 'MV_');
  const proxy = backendProxy(env);
  return {
    plugins: [react()],
    server: { host: '127.0.0.1', port: 5174, strictPort: true, proxy },
    preview: { proxy },
    build: { sourcemap: false },
    test: {
      include: ['src/**/*.test.ts'],
      environment: 'node',
      // 화면 타입과 서버가 선언한 타입의 일치를 검사한다 (src/api/contract.test-d.ts)
      typecheck: { enabled: true, include: ['src/**/*.test-d.ts'] },
    },
  };
});
