import { describe, expect, it } from 'vitest';
import { passEvidenceFromOperating, type PassEvidence } from '../api/passEvidence';
import type { RoutingForecast } from '../api/routingForecast';
import type { NextStep } from './denseReading';
import {
  changedCriteria,
  gateForbids,
  holdAction,
  improveFirst,
  offersFirstInspection,
  storedFirst,
  inspectionBlock,
  pretrainedForbids,
  serverTrialOnly,
  modelGate,
  passLineProjects,
} from './nextStep';
import { passHold } from '../api/homeHooks';
import { anomaly, inspection } from '../messages';
import { evidence as E, holdAdvice, offeredAdvice } from '../messages.evidence';
import { applyBar } from '../messages.review';
import { weak } from '../messages.weak';

const evidence = (over: Partial<PassEvidence>): PassEvidence => ({
  modelId: 'm',
  threshold: 0.5,
  reason: 'miss_bound_exceeded',
  override: null,
  missRateTarget: 0.05,
  defects: 1,
  misses: 0,
  upper95: null,
  needed: 10,
  onlyGood: false,
  targetReviewShare: null,
  reviewRanking: [],
  ...over,
});

describe('검사 금지인 모델은 어디서도 검사를 권하지 않는다', () => {
  const r = (next: NextStep | null, recall: 'zero' | 'low' | null = null) => ({ next, recall });

  it('위치가 약하거나 승인된 사전 학습 파일이 없으면 검사 금지다', () => {
    expect(inspectionBlock(r('recall', 'low'))).toBe('recall');
    expect(inspectionBlock(r('recall'))).toBe('recall');
    expect(inspectionBlock(r('pretrainedFile', 'zero'))).toBe('pretrainedFile');
    // 다음 할 일이 사전 학습 설정이어도 위치를 찾지 못했으면 검사 금지다
    expect(inspectionBlock(r('pretrainedOn', 'zero'))).toBe('recall');
    expect(inspectionBlock(r('pretrainedOff', 'low'))).toBe('recall');
  });

  it('위치만 사람이 확인하면 되는 모델, 판단이 없는 작업은 막지 않는다', () => {
    expect(inspectionBlock(r('checkLocations'))).toBe(null);
    expect(inspectionBlock(r('falseMarks'))).toBe(null);
    expect(inspectionBlock(r('pretrainedHash'))).toBe(null);
    expect(inspectionBlock(r(null))).toBe(null);
    expect(inspectionBlock(null)).toBe(null);
  });

  it('검사 시작 화면: 검사 금지가 보류보다 앞서고, 검사 금지만 시작을 막는다', () => {
    const held = evidence({ reason: 'insufficient_localization' });
    expect(modelGate({ reading: r('recall', 'low'), evidence: held })).toBe('recall');
    expect(modelGate({ reading: r('pretrainedFile') })).toBe('pretrainedFile');
    expect(gateForbids('recall')).toBe(true);
    expect(gateForbids('pretrainedFile')).toBe(true);
    expect(modelGate({ evidence: evidence({}) })).toBe('held');
    expect(modelGate({ evidence: evidence({ reason: 'scratch_initialization' }) })).toBe('scratch');
    expect(gateForbids('held')).toBe(false);
    expect(gateForbids('scratch')).toBe(false);
    expect(modelGate({ reading: r('checkLocations'), evidence: evidence({ reason: null }) })).toBe(
      null,
    );
    expect(modelGate({})).toBe(null);
  });

  it('담당자가 먼저 허용한 모델은 보류 한 줄을 두지 않는다', () => {
    expect(modelGate({ evidence: evidence({ override: { actor: 'a', at: 1 } }) })).toBe(null);
  });
});

describe('보류의 주 행동은 원인을 따른다', () => {
  it('처음부터 학습과 약한 위치는 다시 학습이다', () => {
    expect(holdAction('scratch_initialization')).toBe('retrain');
    expect(holdAction('insufficient_localization')).toBe('retrain');
  });

  it('현장 근거 부족과 표본 기한 초과는 모든 작업에서 검사 결과 확인이다 (다시 학습하면 근거가 0부터)', () => {
    expect(holdAction('miss_bound_exceeded')).toBe('inspections');
    expect(holdAction('no_independent_defect_check')).toBe('inspections');
    expect(holdAction('unmeasured_pass_miss')).toBe('miss');
    expect(holdAction('overdue_audit')).toBe('inspections');
  });

  it('사진이 원인인 사유에만 불량 사진 추가를 둔다', () => {
    expect(holdAction('independent_defect_missed')).toBe('photos');
    expect(holdAction('calibration_defect_missed')).toBe('photos');
    expect(holdAction('normal_label_changed')).toBe('role');
  });

  it('합격 기준이 없는 모델에는 불량 사진 추가를 두지 않고, 열 수 있는 학습이 있을 때만 다시 학습을 둔다', () => {
    const line = { cause: 'model_kind' as const, advice: '' };
    // 이전 버전에서 이름표 3개 이상으로 학습한 모델도 다시 학습하면 합격 기준이 생긴다.
    for (const reason of [
      'no_training_pass_cutoff',
      'more_than_two_labels',
      'model_without_pass_cutoff',
      'trained_from_nothing',
    ]) {
      expect(holdAction(reason, { ...line, retrain: true })).toBe('retrain');
      expect(holdAction(reason, { ...line, retrain: false })).toBe('none');
      expect(holdAction(reason)).toBe('none');
    }
  });

  it('원인을 사진이나 학습으로 풀 수 없으면 주 단추를 두지 않는다', () => {
    expect(holdAction('unverifiable_inputs')).toBe('none');
    expect(holdAction('label_added_after_training')).toBe('retrain');
    expect(holdAction('rotated_pass_not_offered')).toBe('none');
    expect(holdAction('something_new')).toBe('none');
    expect(holdAction(null)).toBe('none');
  });

  it('새 보류 사유마다 근거 보기의 문장과 한 줄 요약이 있다', () => {
    for (const r of [
      'overdue_audit',
      'unverifiable_inputs',
      'scratch_initialization',
      'rotated_pass_not_offered',
      'insufficient_localization',
      'drift_hold',
      'drift_no_reference',
      'drift_calculation_failed',
      'drift_collecting',
      'stop_unconfirmed',
    ]) {
      expect(E.reason[r]).toBeTruthy();
      expect(E.summary.held[r]).toBeTruthy();
      expect(inspection.reasons[r]).toBeTruthy();
    }
  });
});

it('합격 기준을 정하지 못하는 모델의 답은 하나이고, 파일은 자동 합격을 열 수 있을 때만 권한다 (S478)', () => {
  for (const r of ['trained_from_nothing', 'model_without_pass_cutoff', 'more_than_two_labels']) {
    expect(E.reason[r]).toBeUndefined();
    expect(E.summary.held[r]).toBeTruthy();
    expect(inspection.reasons[r]).toBeTruthy();
    expect(holdAdvice(r, 'fast_classifier')).toContain('사전 학습 파일');
    expect(holdAdvice(r)).toBe(E.opens.none);
    expect(holdAdvice(r, null)).not.toContain('파일');
  }
  // 자동 합격을 열지 않는 버전에서는 그 길을 권하지 않고, 그래도 남는 일만 말한다 (R671)
  for (const r of ['trained_from_nothing', 'model_without_pass_cutoff', 'more_than_two_labels']) {
    expect(offeredAdvice(false, r, 'fast_classifier')).toBeNull();
    expect(offeredAdvice(true, r)).toBe(E.opens.none);
  }
  expect(offeredAdvice(false, 'overdue_audit')).toBe(holdAdvice('overdue_audit'));
  expect(offeredAdvice(false, null)).toBeNull();
  expect(holdAdvice('miss_bound_exceeded')).toBe(E.reason.miss_bound_exceeded);
  expect(holdAdvice('something_new')).toBe(E.reason.other);
  const operating = {
    modelId: 'm',
    status: 'held',
    reason: 'trained_from_nothing',
    missRateUpper95: null,
  };
  expect(passEvidenceFromOperating({ ...operating, remedy: 'fast_classifier' })?.remedy).toBe(
    'fast_classifier',
  );
  expect(passEvidenceFromOperating({ ...operating, remedy: null })?.remedy).toBeUndefined();
});

describe('불량 검증 없음은 한 낱말이다', () => {
  it('결과 알약, 설정의 시작 방식, 이상 영역 큰 숫자, 현장 적용이 같은 말을 쓴다', () => {
    const term = E.state.goodOnly;
    expect(term).toBe('불량 검증 없음');
    expect(E.state.unverified).toContain(term);
    expect(E.settings.mode.pass_while_unverified.label).toContain(E.state.unverified);
    expect(anomaly.bigCaptionUnverified).toBe(term);
    expect(anomaly.headlineUnverified(36)).toContain(term);
    expect(applyBar.unverifiedLead).toContain(term);
    expect(JSON.stringify(E)).not.toContain('미검증');
  });

  it('양품만 결과의 사실 문장은 할 일을 권하지 않는다 (권하는 일은 자동 합격 블록 하나)', () => {
    expect(anomaly.missNone).not.toMatch(/하십시오|추가|다시 학습/);
  });
});

describe('오늘: 담당자의 자동 합격 줄', () => {
  const p = (id: string, manage: boolean) => ({
    id,
    access: { actions: manage ? ['read', 'manage'] : ['read', 'review'] },
  });

  it('관리하는 프로젝트마다, 요약에 보류 여부가 있으면 알림이 없어도 한 줄', () => {
    const held = new Map([
      ['a', true],
      ['b', false],
      ['c', true],
    ]);
    expect(
      passLineProjects([p('a', true), p('b', true), p('c', false), p('d', true)], held).map(
        (x) => x.id,
      ),
    ).toEqual(['a', 'b']);
  });

  it('평가 중이라 아직 모르는 프로젝트도 줄이 있다', () => {
    const held = new Map([['a', null]]);
    expect(passLineProjects([p('a', true), p('b', true)], held).map((x) => x.id)).toEqual(['a']);
    expect(passHold(held, 'a')).toBeNull();
    expect(passHold(held, 'b')).toBe(false);
  });

  it('작업자에게는 줄이 없다 (재검이 먼저)', () => {
    expect(passLineProjects([p('a', false)], new Map([['a', true]]))).toEqual([]);
  });
});

describe('진행 문장은 조건을 본문에 둔다', () => {
  it('하나도 놓치지 않으면', () => {
    expect(E.progress(86)).toContain('86개를 더 확인하고 하나도 놓치지 않으면');
  });
});

describe('자동 합격 기준 한 폼: 성공 문장은 바뀐 항목만 말한다', () => {
  it('바뀐 항목만 순서대로 고른다', () => {
    expect(
      changedCriteria(
        { miss: 0.1, share: 0.1, audit: 7, mode: 'pass_while_unverified' },
        { miss: 0.05, share: 0.1, audit: 5, mode: 'pass_while_unverified' },
      ),
    ).toEqual(['miss', 'audit']);
    expect(changedCriteria({ miss: 0.05 }, { miss: 0.05, audit: 5 })).toEqual([]);
  });

  it('보이지 않는 항목은 비교하지 않는다', () => {
    expect(changedCriteria({ miss: 0.05, audit: 9 }, { miss: 0.05 })).toEqual([]);
  });

  it('문장이 항목 이름을 쓴다', () => {
    expect(
      E.settings.saved([E.settings.fieldName.miss, E.settings.fieldName.audit].join(', ')),
    ).toBe('저장했습니다: 놓친 불량 비율 목표, 표본 확인 비율.');
  });
});

describe('단위는 제목과 같다', () => {
  it('정답과 짝이 없는 표시는 중복일 수 있어 불량이 없다고 단정하지 않습니다', () => {
    expect(weak.item.falseMarks(4, weak.unit.segmentation, false)).toBe(
      '정답과 짝이 맞지 않은 영역이 4개 있습니다. 같은 불량을 중복으로 표시한 경우도 포함합니다.',
    );
    expect(weak.item.falseMarks(148, weak.unit.detection, true)).toBe(
      '정답과 짝이 맞지 않은 박스가 148개 있습니다. 맞게 찾은 수보다 많습니다.',
    );
  });

  it('닫힘 이유는 건이 아니라 개로 센다', () => {
    expect(E.closed.auditMiss(1)).toContain('불량 1개가');
    expect(E.closed.fieldMiss(2)).toContain('불량 2개가');
  });
});

describe('사전 학습 파일 없이 학습한 모델은 지정할 수 있다고 하지 않는다', () => {
  const next = (value: string) => ({ recall: null, next: value }) as never;
  it('서버 설정으로 끈 모델도 위치 검증을 통과해야 비운영 검사를 알린다', () => {
    const allowed = { recall: null, next: 'pretrainedServer' } as const;
    expect(serverTrialOnly(allowed)).toBe(true);
    expect(inspectionBlock(allowed)).toBeNull();
    for (const recall of ['low', 'zero'] as const) {
      expect(serverTrialOnly({ ...allowed, recall })).toBe(false);
      expect(inspectionBlock({ ...allowed, recall })).toBe('recall');
    }
    expect(serverTrialOnly({ ...allowed, next: 'pretrainedFile' })).toBe(false);
    expect(serverTrialOnly(null)).toBe(false);
  });
  it('파일이 없었거나 서버 설정이 끈 경우만 해당한다', () => {
    expect(pretrainedForbids(next('pretrainedFile'))).toBe(true);
    expect(pretrainedForbids(next('pretrainedServer'))).toBe(true);
    expect(pretrainedForbids(next('pretrainedOn'))).toBe(false);
    expect(pretrainedForbids(next('checkLocations'))).toBe(false);
    expect(pretrainedForbids(null)).toBe(false);
  });
});

describe('저장 평가와 현장 확인이 동시에 부족할 때', () => {
  const held = { reason: 'miss_bound_exceeded', verified: false };
  const recorded = {
    split: 'val',
    defects: 14,
    minimum: 30,
    missed: 0,
    missedLocations: 0,
    met: false,
    needed: 16,
  };
  const forecast = {
    modelId: 'm',
    held: true,
    auditPercent: 5,
    stored: recorded,
    fastest: ['add_defects_and_retrain', 'confirm_defects'],
  } satisfies RoutingForecast;
  it('저장 평가에 필요한 쪽을 먼저 안내하며 장수와 놓친 위치를 구분한다', () => {
    expect(storedFirst(held, forecast)).toEqual(recorded);
    expect(storedFirst({ reason: 'stored_evaluation_required' }, forecast)).toEqual(recorded);
    expect(E.storedFirst(recorded)).toContain('검증 불량 사진 14장 / 필요 30장 · 놓친 불량 0장');
    expect(E.storedFirst({ ...recorded, split: 'test', units: 5 })).toContain(
      '시험 불량 사진 14장(독립 불량 5건) / 필요 30건',
    );
    const missed = { ...recorded, defects: 31, needed: 0, missedLocations: 1, split: 'test' };
    expect(
      storedFirst(held, { ...forecast, stored: missed, fastest: ['retrain_without_misses'] }),
    ).toEqual(missed);
    expect(E.storedFirst(missed)).toContain(
      '시험 불량 사진 31장 / 필요 30장 · 놓친 불량 0장 · 위치를 찾지 못한 불량 사진 1장',
    );
    expect(E.storedFirst({ ...recorded, split: null, defects: 0 })).not.toContain('놓친 불량 0장');
  });
  it('근거가 충분하거나 다른 사유로 중지한 경우에는 보강으로 돌리지 않는다', () => {
    expect(storedFirst(held)).toBeNull();
    expect(
      storedFirst(held, {
        ...forecast,
        stored: { ...recorded, met: true, defects: 32, needed: 0 },
      }),
    ).toBeNull();
    expect(storedFirst(held, { ...forecast, fastest: ['finish_pass_candidates'] })).toBeNull();
    expect(storedFirst(held, { ...forecast, regionHold: 'inspection_region_changed' })).toBeNull();
    expect(storedFirst(held, { ...forecast, holdReason: 'overdue_audit' })).toBeNull();
    expect(
      storedFirst(
        { ...held, passCriterion: { rule: 'manager_exception', reason: '임시 운용' } },
        forecast,
      ),
    ).toBeNull();
    for (const reason of [
      'scratch_initialization',
      'insufficient_localization',
      'confirmed_pass_miss',
      'overdue_audit',
      'redesignation_confirmation_required',
    ]) {
      expect(storedFirst({ ...held, reason }, forecast)).toBeNull();
    }
  });
});

describe('결과에서 첫 검사로 가는 단추', () => {
  const base = {
    designated: false,
    forbidden: false,
    quiet: true,
    missed: false,
    recordedMissed: false,
    checking: false,
  };
  it('지정 전에 놓친 불량이 있으면 보류 중이어도 모델 개선이 먼저다', () => {
    expect(improveFirst(base)).toBe(false);
    expect(improveFirst({ ...base, missed: true, recordedMissed: true })).toBe(true);
    // 영역 상태를 읽는 동안에도 저장된 평가의 놓친 불량을 숨기지 않는다
    expect(improveFirst({ ...base, checking: true, recordedMissed: true })).toBe(true);
    // 바뀐 영역으로 다시 재어 놓친 불량이 없으면 지금 값을 따른다
    expect(improveFirst({ ...base, recordedMissed: true })).toBe(false);
  });
  it('검사 금지이면 검사도 이 단추도 권하지 않고, 지정한 뒤에는 보류 블록의 단추를 되풀이하지 않는다', () => {
    expect(improveFirst({ ...base, forbidden: true, missed: true })).toBe(false);
    expect(improveFirst({ ...base, designated: true, missed: true })).toBe(false);
    expect(improveFirst({ ...base, designated: true, missed: true, quiet: false })).toBe(true);
  });

  const ready = { blocked: false, hasModel: true, pending: false, failed: false, gate: null };
  const may = { operate: true, pretrainingBlocked: false };
  it('현황은 검사할 수 있다고 확인했을 때만 폴더 검사를 권한다', () => {
    expect(offersFirstInspection(ready, may)).toBe(true);
    expect(offersFirstInspection({ ...ready, gate: 'held' }, may)).toBe(true);
    for (const state of [
      { ...ready, pending: true },
      { ...ready, failed: true },
      { ...ready, blocked: true },
      { ...ready, hasModel: false },
      { ...ready, gate: 'recall' as const },
      { ...ready, gate: 'pretrainedFile' as const },
    ])
      expect(offersFirstInspection(state, may)).toBe(false);
    expect(offersFirstInspection(ready, { ...may, operate: false })).toBe(false);
    expect(offersFirstInspection(ready, { ...may, pretrainingBlocked: true })).toBe(false);
  });
});
