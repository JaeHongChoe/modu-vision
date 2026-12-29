import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import type { UnlinkedRejects } from '../../api/generated';
import { UnlinkedRejectNotice } from './UnlinkedRejectNotice';

const reject = (changes: Partial<UnlinkedRejects['items'][number]>) => ({
  decisionId: 'abcdef0123-14',
  run: 'abcdef0123',
  photoId: 14,
  name: 'part.png',
  why: 'picture' as const,
  at: '2026-12-01T05:10:00Z',
  openable: true,
  ...changes,
});

const show = (count: number, ...items: UnlinkedRejects['items']) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <UnlinkedRejectNotice projectId="p1" rejects={{ count, items }} />
    </MemoryRouter>,
  );

it('원본이 없는 불합격은 부품 보관과 복원, 삭제 시 보류 해제를 알린다', () => {
  const shown = show(1, reject({}));
  expect(shown).toContain('불합격 기록 1건을 해당 사진과 연결할 수 없습니다');
  expect(shown).toContain('원본 사진을 확인할 수 없음');
  expect(shown).toContain('part.png · 검사 abcdef · 사진 14번');
  expect(shown).toContain('href="/p/p1/operate/inspect/abcdef0123"');
  expect(shown).not.toContain('이 사진을 다시 판정하십시오.');
  expect(shown).toContain('부품을 따로 보관하고 서버 관리자에게 원본 사진의 복원을 요청하십시오.');
  expect(shown).toContain('이 기록에 따른 프로젝트 전체의 합격 보류가 풀리며');
  expect(shown).not.toContain('그 밖에');
});

it('검사 파일도 읽을 수 없으면 여는 링크 대신 복원을 안내하고, 라인 기록은 재검 화면을 연다', () => {
  const shown = show(
    3,
    reject({ why: 'record', name: null, openable: false }),
    reject({ why: 'line', run: null, photoId: null, decisionId: 'line/1' }),
  );
  expect(shown).not.toContain('검사 열기');
  expect(shown).toContain('이름을 알 수 없는 사진 · 검사 abcdef');
  expect(shown).toContain('이 검사의 백업 복원을 요청하십시오.');
  expect(shown).toContain('part.png · 라인 기록');
  expect(shown).toContain('href="/p/p1/operate/inspect/line/line%2F1"');
  expect(shown).toContain('그 밖에 1건이 더 있습니다.');
  const lost = show(1, reject({ why: 'line', run: null, photoId: null, openable: false }));
  expect(lost).not.toContain('다시 판정</a>');
  expect(lost).toContain('결정 기록의 백업 복원을 요청하십시오.');
});
