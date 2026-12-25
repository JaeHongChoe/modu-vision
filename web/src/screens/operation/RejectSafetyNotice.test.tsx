import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';
import type { Calibration, RejectSafety } from '../../api/calibration';
import { RejectSafetyNotice } from './RejectSafetyNotice';

const read = vi.hoisted(() => ({
  asked: [] as (string | null | undefined)[],
  answer: undefined as unknown,
  ok: true,
}));

vi.mock('../../api/calibration', async (original) => ({
  ...(await original<object>()),
  useRejectSafety: () => ({
    data: { items: [stopped('job_old'), stopped('job_active')] },
    isSuccess: true,
  }),
  useCalibration: (_project: string, model: string | null | undefined) => {
    read.asked.push(model);
    return { data: read.answer, isSuccess: read.ok && read.answer !== undefined };
  },
}));

const stopped = (modelId: string): RejectSafety => ({
  modelId,
  since: 0,
  samples: 4,
  overturned: 4,
  overturnLower95: 0.4,
  limit: 0.05,
  suspended: true,
  suspendedAt: '2026-12-01T05:10:00Z',
  calibrationHold: false,
});

/** 서버의 `ready`는 확인한 사진 수만 본다 (backend/api/v2/calibration.py). */
const counted = (confirmed: number, rejects: number, changes: Partial<Calibration> = {}) =>
  ({
    available: true,
    confirmed,
    minimumPhotos: 100,
    confirmedRejectCandidates: rejects,
    minimumRejectCandidates: 10,
    ready: confirmed >= 100,
    ...changes,
  }) as Calibration;

const show = (props: Partial<Parameters<typeof RejectSafetyNotice>[0]> = {}) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <RejectSafetyNotice projectId="p1" activeModelId="job_active" canDesignate {...props} />
    </MemoryRouter>,
  );

beforeEach(() => {
  read.asked = [];
  read.answer = undefined;
  read.ok = true;
});

it('모자란 두 수를 서버가 준 최소 수와 함께 말하고, 맞출 수 있다고 하지 않는다', () => {
  read.answer = counted(10, 3);
  const shown = show();
  expect(read.asked).toEqual(['job_active']);
  expect(shown).toContain('기준을 다시 맞추려면 확인한 사진이 90장 더 필요합니다.');
  expect(shown).toContain('모델이 불량으로 본 사진 가운데 확인한 사진이 7장 더 필요합니다.');
  expect(shown).toContain(
    '확인한 사진 10장 / 최소 100장 · 그중 모델이 불량으로 본 사진 3장 / 최소 10장',
  );
  expect(shown).toContain('기준 맞춤 보기');
  expect(shown).not.toContain('기준 다시 맞추기');
  // 운영 모델이 아닌 모델의 중지에는 붙이지 않는다
  expect(shown.match(/reject-refit-needs/g)).toHaveLength(1);
});

it('사진 수는 찼으나 모델이 불량으로 본 사진이 모자라면 그 수만 말한다', () => {
  read.answer = counted(120, 6);
  const shown = show();
  expect(shown).not.toContain('기준을 다시 맞추려면');
  expect(shown).toContain('확인한 사진이 4장 더 필요합니다.');
  expect(shown).toContain('확인한 사진 120장 / 최소 100장');
  expect(shown).not.toContain('기준 다시 맞추기');
});

it('두 수가 모두 차면 기준을 다시 맞추게 한다', () => {
  read.answer = counted(100, 10);
  const shown = show();
  expect(shown).not.toContain('reject-refit-needs');
  expect(shown).toContain('기준 다시 맞추기');
  // 판정이 엇갈린 사진이 있으면 수가 차도 서버의 ready는 false다
  read.answer = counted(100, 10, { ready: false });
  expect(show()).not.toContain('기준 다시 맞추기');
});

it('아직 읽지 못했거나 조회에 실패하면 지금까지의 알림 그대로다', () => {
  const before = show();
  expect(before).toContain('기준 다시 맞추기');
  expect(before).not.toContain('더 필요합니다');
  read.answer = counted(10, 3);
  read.ok = false;
  expect(show()).toBe(before);
});

it('기준 맞춤을 쓸 수 없는 모델에는 장수를 말하지 않고, 짧은 알림은 묻지 않는다', () => {
  read.answer = counted(0, 0, { available: false, ready: false });
  const shown = show();
  expect(shown).not.toContain('더 필요합니다');
  expect(shown).not.toContain('기준 다시 맞추기');
  read.asked = [];
  show({ compact: true });
  show({ withAction: false });
  expect(read.asked).toEqual([null, null]);
});
