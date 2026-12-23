import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, it } from 'vitest';
import { passEvidenceFromOperating, passEvidenceFromPolicy } from './api/passEvidence';
import { changeSentence } from './domain/driftWatch';
import { fieldNotice } from './domain/fieldNotice';
import { evidenceState } from './domain/passEvidence';
import { inspection } from './messages';
import { assistantLocal } from './messages.assistantLocal';
import { calibration } from './messages.calibration';
import { evidence } from './messages.evidence';
import { home } from './messages.home';
import { stoppedRun } from './messages.inspect';
import { line } from './messages.line';
import { overview } from './messages.operation';
import { organize } from './messages.organize';
import { applyBar, runStart } from './messages.review';
import { trends } from './messages.trends';
import { evidenceSummary } from './screens/result/PassEvidence';

// 각 항목은 서로 무관하게 고칠 수 있다. 통과로 바뀌면 해당 fails 표시를 지운다.
it('도우미의 주소 범위만으로 사내망 안에 머문다고 보장하지 않는다', () => {
  expect(assistantLocal.panelLocalNote).not.toContain('사내망 밖으로 나가지 않습니다');
});

it('도우미 설정도 기본 허용 범위에 공유 주소가 있음을 알린다', () => {
  expect(assistantLocal.providerLocalHelp).toContain('공유 주소');
});

it('목표를 강화하기 전의 알림으로 현재 자동 합격을 단정하지 않는다', () => {
  const notice = fieldNotice({
    type: 'field_pass_miss',
    gate: { reviewAllNormal: false, verified: true, independentDefects: 200, independentMisses: 1 },
    previousGate: { reviewAllNormal: false },
  });
  const text = notice?.kind === 'missStillOpen' ? evidence.notice.missStillOpen('검사') : '';
  expect(text).not.toContain('자동 합격은 허용 상태입니다');
});

it('과거 알림에 놓친 수가 없으면 놓친 것이 없다고 쓰지 않는다', () => {
  const notice = fieldNotice({ type: 'field_gate_opened', gate: { independentDefects: 100 } });
  const basis = notice?.basis;
  expect(basis ? evidence.notice.openedBasis(basis.defects, basis.misses) : '').not.toContain(
    '놓친 것 없음',
  );
});

it('기준 맞춤은 현장 불량 200개 중 1개를 놓쳐도 목표를 충족할 수 있다', () => {
  expect(calibration.rules(0.05, 30, 10).join(' ')).not.toContain('놓친 불량 없이 확정한');
});

it('시작 설정의 97개는 놓침이 없는 경우의 예시다', () => {
  expect(evidence.settings.mode.hold_until_verified.cost(97, '5%')).not.toContain(
    '놓친 불량 없이 불량 부품 97개를 확인해야',
  );
});

it('점수 분포만 바뀌고 중앙값이 같으면 양품 쪽으로 이동했다고 쓰지 않는다', () => {
  const text = changeSentence({
    key: 'score',
    level: 2,
    m: 198,
    n: 200,
    value: 1,
    recent: 0.5,
    reference: 0.5,
    direction: 'down',
  });
  expect(text).not.toContain('양품 쪽으로 이동했습니다');
});

it('실시간 검사는 파일 도착 즉시 판정한다고 약속하지 않는다', () => {
  expect(line.entry.lead).not.toContain('바로 판정합니다');
});

it('삭제한 운영 검사 합계는 삭제 당시의 하한임을 밝힌다', () => {
  expect(overview.todo.deleted(3, true)).toContain('삭제 당시 확인 대기 최소 3장');
});

const manual = readFileSync(join(__dirname, '../../docs/manual/reports.md'), 'utf8');
it('설명서에서 재검 35장 중 31장만 확정했을 때 나머지 4장은 확인 대기다', () => {
  expect(manual.split('\n').find((row) => row.includes('재검 35장'))).toContain('확인 대기 4장');
});

for (const [label, text] of [
  ['오늘', home.review.count(2)],
  ['운영 현황', overview.todo.review(2)],
  ['검사 시작 제목', runStart.startTitle(2)],
  ['검사 완료', inspection.runLead.attention(2)],
  ['두 사람 확인', inspection.runLead.attentionWithSecond(2)],
  ['검사 중지', inspection.runLead.abortedAttention(2)],
  ['사진 대기', stoppedRun.queued(1, 2)],
  ['접수분 처리 완료', stoppedRun.attentionAllProcessed(2)],
  ['복사 전', inspection.copyPendingWarn(2)],
] as const) {
  it(label + '에서 사람이 아직 확정하지 않은 장수를 확인 대기로 부른다', () => {
    expect(text).toContain('확인 대기 2장');
  });
}

it('현재 노출하는 짧은 문장에서도 곳과 기본 단위 개를 각각 확인한다', () => {
  expect(applyBar.missedShort(2, '곳')).toBe('평가 사진에서 놓친 불량이 2곳 있습니다.');
  expect(applyBar.missedShort(3)).toBe('평가 사진에서 놓친 불량이 3개 있습니다.');
});

it('전수 확인이 설정된 이전 정책을 현장 검증을 통과한 허용으로 읽지 않는다', () => {
  const policy = passEvidenceFromPolicy({
    reviewAllNormal: true,
    reason: null,
    independentDefects: 7,
    independentMisses: 1,
    missRateUpper95: 0.6,
    missRateTarget: 0.05,
  });
  expect(policy && evidenceSummary(policy)).not.toContain('목표 이내입니다');
});

it('현장 검증으로 허용한 모델 수가 없으면 허용 0개로 바꾸지 않는다', () => {
  const units = passEvidenceFromOperating({
    modelId: 'm',
    status: 'held',
    reason: 'miss_bound_exceeded',
    missRateTarget: 0.05,
    registeredUnits: 3,
    verifiedOpenedUnits: null,
  })?.units;
  const text = units && evidence.field.unitsValue(units.registered, units.opened);
  expect(text ?? '').not.toContain('허용 0개');
});

it('운영 추이에서 삭제한 검사의 확인 대기 시점을 밝힌다', () => {
  expect(trends.deletedPending(3)).toContain('삭제 당시');
});

it('운영 추이의 부분 집계에서도 삭제한 검사의 시점을 밝힌다', () => {
  expect(trends.partial.deleted(3)).toContain('삭제 당시');
});

const capture = readFileSync(join(__dirname, '../scripts/capture-screens.ts'), 'utf8');
it('오늘 화면의 기존 캡처 절차는 현재 제목을 기다린다', () => {
  const scene = capture
    .split("name: 'ia-2-home-review'")[1]
    ?.split("name: 'ia-3-home-attached'")[0];
  expect(scene).toContain("getByRole('heading', { name: '" + home.review.title + "' })");
});

it('스냅샷을 삭제할 수 있는 두 역할을 모두 알린다', () => {
  expect(organize.snapshot.manageOnly).toContain('서버 관리자');
});

it('검증 여부가 없는 양품 전용 정책도 명시된 보류 사유를 우선한다', () => {
  const policy = passEvidenceFromPolicy({
    onlyGoodCalibration: true,
    reason: 'drift_hold',
    reviewAllNormal: true,
  });
  expect(policy && evidenceState(policy)).toBe('held');
});

it('보류 중에 생긴 알림도 과거 상태로 기록한다', () => {
  expect(evidence.notice.missWhileHeld('검사')).not.toContain('계속 보류 중입니다');
});

// 기존 시험의 제목에 남아 있는 범위를 검사한다. 위의 실제 문장 검사도 유지한다.
const nextStepTests = readFileSync(join(__dirname, 'domain/nextStep.test.ts'), 'utf8');
it('놓친 수 단위 시험은 기본 단위 개도 확인하거나 범위를 제목에 맞춘다', () => {
  const caseText = nextStepTests
    .split('단위를 지정하지 않으면 개이고 조사가 맞는다')[1]
    ?.split('});')[0];
  expect(caseText).toMatch(/missedShort\(\d+\)[\s\S]*개 있습/);
});
