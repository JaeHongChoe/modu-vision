import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { ApiError, ApiProvider, type Api, type InspectionRun } from '../../api';
import { createFakeApi } from '../../api/fake';
import { withWithdrawals } from '../../api/withdrawalWarnings';
import { ProjectWarnings } from '../ProjectWarnings';
import { keepsPage } from './keepRead';
import { RunReadError, RunReadNotice } from './RunReadError';

const missing = new ApiError('not_found', '검사 작업을 찾을 수 없습니다.');
const down = new ApiError('unreachable', '서버에 연결하지 못했습니다. 잠시 후 다시 시도하십시오.');
const page = (error: unknown, api: Api = createFakeApi()) =>
  renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <ApiProvider api={api}>
        <MemoryRouter>
          <ProjectWarnings projectId="p1" page="" />
          <RunReadError runId="12345678" projectId="p1" error={error} onRetry={() => undefined} />
        </MemoryRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );

describe('검사를 읽지 못한 화면', () => {
  it('없는 검사는 목록으로 가는 길을 두고 다시 시도를 두지 않는다', () => {
    const html = page(missing);
    expect(html).toContain('검사 번호 123456');
    expect(html).toContain('이 검사를 찾을 수 없습니다. 검사 목록에서 다시 여십시오.');
    expect(html).toContain('<a class="crumb" href="/p/p1/operate/inspect"');
    expect(html).not.toContain('다시 시도</button>');
  });

  it('서버가 준 문장을 보이고, 문장이 없을 때만 일반 안내를 쓴다', () => {
    const locked = page(new ApiError('artifact_integrity', '검사 폴더를 확인하십시오.'));
    expect(locked).toContain('검사 폴더를 확인하십시오.');
    expect(locked).not.toContain('이 검사를 불러오지 못했습니다.');
    expect(locked).toContain('다시 시도</button>');
    expect(page(new TypeError('x is undefined'))).toContain('이 검사를 불러오지 못했습니다.');
  });

  it('마지막으로 읽은 합격 취소의 경고는 읽지 못한 동안에도 남는다', async () => {
    const correctionWarning = '수신처의 확인을 기다립니다.';
    const api = withWithdrawals({
      ...createFakeApi(),
      getInspection: async () => ({ correctionWarning }) as InspectionRun,
    });
    expect(page(down, api)).not.toContain(correctionWarning);
    await api.getInspection('p1', '12345678');
    expect(page(down, api)).toContain(correctionWarning);
  });

  it('읽어 둔 화면은 없어진 검사와 권한이 없는 검사에서만 바꾼다', () => {
    expect(keepsPage(down)).toBe(true);
    expect(keepsPage(new ApiError('disk_nearly_full', '저장 공간 부족'))).toBe(true);
    expect(keepsPage(new TypeError('Failed to fetch'))).toBe(true);
    expect(keepsPage(new ApiError('http-503', '조회 실패'))).toBe(true);
    expect(keepsPage(new ApiError('unauthorized', '다시 로그인하십시오.'))).toBe(false);
    expect(keepsPage(missing)).toBe(false);
    expect(keepsPage(new ApiError('http-404', '없음'))).toBe(false);
    expect(keepsPage(new ApiError('forbidden', '권한이 없습니다.'))).toBe(false);
  });

  it('한 줄 안내는 오류 문장과 다시 시도를 함께 둔다', () => {
    const html = renderToStaticMarkup(<RunReadNotice error={down} onRetry={() => undefined} />);
    expect(html).toContain('role="alert"');
    expect(html).toContain(`${down.message} 화면에는 마지막으로 읽은 내용을 표시합니다.`);
    expect(html).toContain('다시 시도</button>');
  });
});
