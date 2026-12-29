import { expect, it } from 'vitest';
import type { ThresholdPreview } from '../api/evaluationCharts';
import { evalCharts } from '../messages.evalcharts';
import { asksNormalLabel } from './checks';
import { recognisedNormalLabel } from './dataset';
import { canFoldPreview, countOutcomes } from './thresholdPreview';

function preview(): ThresholdPreview {
  const row = (name: string, defective: boolean) => ({
    photoId: null,
    name: null,
    truth: name,
    predicted: name,
    score: 0.99,
    defective,
  });
  return {
    task: 'classification',
    split: 'val',
    stricter: 'higher',
    currentThreshold: 0.6,
    selectedThreshold: 0.6,
    defectThreshold: null,
    currentDefectThreshold: null,
    source: 'server',
    adjustable: true,
    fixedReason: null,
    automaticPassHeld: false,
    normalLabels: ['양품'],
    photos: [row('양품', false), row('찍힘', true)],
    sweep: [],
    zeroMissThreshold: 0.6,
  };
}

const decided = { missed: 0, misclassifiedDefects: 0 };

it('검증 불량이 없으면 판단 요약이 0이어도 접지 않는다', () => {
  const p = preview();
  p.photos.pop();
  expect(canFoldPreview(p, decided)).toBe(false);
});

it('판정할 수 없는 검증 불량의 점수를 놓침 0장의 근거로 쓰지 않는다', () => {
  const p = preview();
  p.photos[1]!.score = null;
  expect(canFoldPreview(p, decided)).toBe(false);
});

it('자동 합격 보류로 실제 재검 수가 달라지면 그 안내를 접지 않는다', () => {
  const p = preview();
  p.automaticPassHeld = true;
  const opened = countOutcomes(p, 0.6, false);
  const held = countOutcomes(p, 0.6, true);
  p.sweep = [
    { threshold: 0.6, opened, held, test: opened, passCandidateDefects: opened.missed },
  ];
  expect(canFoldPreview(p, decided)).toBe(false);
});

it('시험 불량이 0장이면 미측정 안내를 접지 않는다', () => {
  const p = preview();
  const opened = countOutcomes(p, 0.6, false);
  const held = countOutcomes(p, 0.6, true);
  const test = { ...opened, defects: 0, good: 2 };
  p.sweep = [{ threshold: 0.6, opened, held, test, passCandidateDefects: opened.missed }];
  expect(canFoldPreview(p, decided)).toBe(false);
});

it('두 가지 양품 이름과 불량 이름뿐인 경우에는 모두 선택을 기다린다', () => {
  for (const names of [
    [' OK ', '정상', '불량'],
    ['NG', '불량'],
    ['양품', 'good', '찍힘'],
  ]) {
    expect(recognisedNormalLabel(names)).toBeNull();
    expect(
      asksNormalLabel({ task: 'goodbad', normalLabel: null }, names, { declined: false }),
    ).toBe(true);
  }
});

it('이름 하나만 양품처럼 보여도 사용자가 답하기 전까지 확인한다', () => {
  const labels = [' gOoD ', 'NG', '불량'];
  expect(asksNormalLabel({ task: 'goodbad', normalLabel: null }, labels, { declined: false })).toBe(
    true,
  );
});

it('이름이 OK여도 자동 지정 권한이 없는 팀원에게 담당자 확인을 안내한다', () => {
  const team = {
    task: 'goodbad' as const,
    normalLabel: null,
    access: { role: 'team', actions: ['read', 'operate'] },
  };
  expect(asksNormalLabel(team, ['OK', 'NG'], { declined: false })).toBe(true);
});

it('미리 보기와 다른 제목의 수치가 저장된 기준임을 밝힌다', () => {
  const title = evalCharts.foldTitle('60%', true);
  expect(title).toMatch(/저장|적용 중/);
  expect(title).toContain('확인할 점');
});
