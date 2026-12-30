import { loadEnv, type ProxyOptions } from 'vite';
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import { closeSync, openSync, readSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

// 설명서 그림에서 원본 크기를 읽는다. 그림을 나중에 불러와도 선택한 절이 밀리지 않는다.
function manualImageSizes() {
  const directory = fileURLToPath(new URL('../docs/manual/images/', import.meta.url));
  const sizes: Record<string, { width: number; height: number }> = {};
  for (const file of readdirSync(directory)) {
    if (file.endsWith('.svg')) {
      const root = readFileSync(join(directory, file), 'utf8').match(/<svg\s[^>]*>/)?.[0];
      const width = Number(root?.match(/\swidth="(\d+)"/)?.[1]);
      const height = Number(root?.match(/\sheight="(\d+)"/)?.[1]);
      if (!width || !height) throw new Error(`설명서 그림의 크기를 확인할 수 없습니다. ${file}`);
      sizes['images/' + file] = { width, height };
      continue;
    }
    if (!file.endsWith('.png')) continue;
    const fd = openSync(join(directory, file), 'r');
    try {
      const header = Buffer.alloc(24);
      if (
        readSync(fd, header) !== header.length ||
        header.readUInt32BE(0) !== 0x89504e47 ||
        header.toString('ascii', 12, 16) !== 'IHDR'
      )
        throw new Error(`설명서 그림의 크기를 확인할 수 없습니다. ${file}`);
      sizes['images/' + file] = { width: header.readUInt32BE(16), height: header.readUInt32BE(20) };
    } finally {
      closeSync(fd);
    }
  }
  return sizes;
}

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
    define: { __MANUAL_IMAGE_SIZES__: JSON.stringify(manualImageSizes()) },
    // 도움말은 저장소의 docs/manual을 번들에 넣는다. 개발 서버가 웹 폴더 밖의 그 파일을 읽게 한다.
    server: { host: '127.0.0.1', port: 5174, strictPort: true, proxy, fs: { allow: ['..'] } },
    preview: { proxy },
    build: { sourcemap: false },
    test: {
      // .tsx 시험(JSX로 그림을 그려 보는 시험)도 함께 돈다. 한쪽만 적으면 다른 쪽은 조용히 빠진다.
      include: ['src/**/*.test.{ts,tsx}'],
      environment: 'node',
      // 화면의 시각은 현장 시간대를 따른다. 시험의 현장은 Asia/Seoul이고(testSetup.ts) 브라우저의 시계는 뉴욕이다.
      // 두 시계가 다르므로 브라우저의 시계를 읽는 화면은 시험에서 드러난다. 다른 시계가 필요한 시험은 스스로 정한다.
      env: { TZ: 'America/New_York' },
      setupFiles: ['./src/testSetup.ts'],
      // 화면 타입과 서버가 선언한 타입의 일치를 검사한다 (src/api/contract.test-d.ts)
      typecheck: { enabled: true, include: ['src/**/*.test-d.ts'] },
    },
  };
});
