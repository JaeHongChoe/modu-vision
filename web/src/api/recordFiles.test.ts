import { expect, it } from 'vitest';
import { friendlyMessage } from './errors';
import { Http } from './http/client';
import { currentStartCheck } from './startCheck';

it('다른 프로그램이 기록을 쓰는 동안에는 업그레이드 안내를 열지 않는다', async () => {
  const code = 'record_file_in_use';
  const http = new Http({
    fetch: async () => new Response(JSON.stringify({ code, message: 'test' }), { status: 503 }),
  });
  await expect(http.get('/projects/ab12cd34/photos')).rejects.toMatchObject({
    code,
    message:
      '다른 프로그램이 이 프로젝트의 기록 파일을 사용하고 있어 지금 읽거나 저장할 수 없습니다. 잠시 후 다시 시도하십시오. 계속되면 관리자가 서버에서 이 파일을 사용하는 프로그램을 확인하십시오.',
  });
  expect(currentStartCheck()).toBeNull();
});

it('평가가 끝나지 않은 경우에는 이전 평가와 다음 조치를 안내한다', () => {
  expect(friendlyMessage('evaluation_not_made', 'test')).toBe(
    '평가를 완료하지 못했습니다. 이전 평가가 있으면 그대로 유지됩니다. 다시 평가하십시오. 계속되면 관리자가 서버 로그를 확인하십시오.',
  );
});
