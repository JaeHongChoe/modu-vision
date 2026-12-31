import { build } from 'vite';

/** 부분 화면 하나만 있는 시험 화면의 코드 */
export async function screenCode(entry: string) {
  const bundle = await build({
    configFile: false,
    logLevel: 'error',
    define: { 'process.env.NODE_ENV': '"production"' },
    build: { write: false, lib: { entry, name: 'Part', formats: ['iife'] } },
  });
  const result = Array.isArray(bundle) ? bundle[0] : bundle;
  if (!result || !('output' in result)) throw Error('시험 화면을 준비하지 못했습니다.');
  const script = result.output.find((chunk) => chunk.type === 'chunk');
  if (!script) throw Error('시험 화면의 코드가 없습니다.');
  return script.code;
}
