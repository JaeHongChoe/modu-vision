import { expect, it } from 'vitest';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ApiProvider, type Api, type Project } from '../../api';
import { fieldCounts, passEvidenceFromOperating } from '../../api/passEvidence';
import { opened } from '../../api/release.fixture';
import { holdAction } from '../../domain/nextStep';
import { evidence as M } from '../../messages.evidence';
import { PassCriterionCard } from '../operation/PassCriterionCard';
import {
  EvidenceDetails,
  evidenceSummary,
  ReentryDetails,
  refusalReason,
  totalNeed,
} from './PassEvidence';

it('앞선 검사에서 두 사람 확인이 남은 경우 첫 판정을 고치는 경로와 구분합니다', () => {
  const field = {
    caught: 1,
    missed: 0,
    secondChecksPending: 1,
    pendingDeadline: 1760000000,
    waitingForReview: {
      secondCheck: true,
      runId: 'r',
      rowId: 4,
      decisionId: 'r-4',
    },
  };
  expect(fieldCounts(field)).toMatchObject({
    caught: 1,
    secondChecksPending: 1,
    pendingDeadline: 1760000000,
    waitingForReview: { secondCheck: true, rowId: '4' },
  });
  expect(fieldCounts({ ...field, secondChecksPending: -1 })).not.toHaveProperty(
    'secondChecksPending',
  );
});

it('자동 합격 예외를 허용하지 않는 이유와 해결 경로를 설정에도 표시한다', () => {
  expect(refusalReason('normal_label_changed')).toContain('양품 이름표를 확인');
  const advice =
    '‘분류 경량형’ 모델에는 합격 기준을 정할 수 없어 자동 합격이 열리지 않습니다. 학습 설정에서 ‘빠른 분류’를 선택해 다시 학습하십시오.';
  const line = { cause: 'model_kind' as const, retrain: true, advice };
  expect(refusalReason('no_training_pass_cutoff', undefined, line)).toContain(advice);
  for (const text of [
    refusalReason('no_training_pass_cutoff', undefined, line),
    refusalReason('no_training_pass_cutoff'),
    M.summary.held.no_training_pass_cutoff,
    M.reason.no_training_pass_cutoff,
  ])
    expect(text).not.toMatch(/불량 사진/);
  expect(refusalReason('overdue_audit')).toContain('대기 중인 표본을 확인');
  expect(refusalReason('insufficient_localization')).toContain('이름표를 고치고 다시 학습');
  // 합격 기준을 정하지 못하는 모델: 근거를 더 확인하라고 하지 않고, 열 길이 있을 때만 다시 학습을 권한다 (S478).
  for (const reason of [
    'trained_from_nothing',
    'model_without_pass_cutoff',
    'more_than_two_labels',
  ]) {
    expect(refusalReason(reason, 'fast_classifier')).toContain('‘빠른 분류’ 모델로 다시 학습');
    expect(refusalReason(reason)).not.toMatch(/다시 학습|필요한 근거/);
  }
  for (const reason of ['unfamiliar', 'constructor'])
    expect(refusalReason(reason)).toContain('결과 확인에서 보류 사유');
});

it('영역을 바꾸고 허용 사유가 남아 있어도 실제 중지 사유와 해제 조건을 먼저 표시한다', () => {
  const base = {
    modelId: 'current',
    threshold: 0.99,
    override: null,
    missRateTarget: 0.05,
    defects: 0,
    misses: 0,
    upper95: null,
    needed: null,
    onlyGood: false,
    targetReviewShare: null,
    reviewRanking: [],
    closedAgainReason: 'confirmed_pass_miss',
    passCriterion: { rule: 'manager_exception' as const, reason: '예외 사유' },
  };
  const summary = (reason: string) => evidenceSummary({ ...base, reason }, (x) => x);
  const field = fieldCounts({ caught: 0, missed: 0, deletedReview: true });
  expect(evidenceSummary({ ...base, field, reason: 'overdue_audit' }, (x) => x)).toContain(
    '삭제한 검사',
  );
  expect(fieldCounts({ caught: 0, missed: 0, deletedReview: 'false' })).not.toHaveProperty(
    'deletedReview',
  );
  expect(summary('confirmed_pass_miss')).toContain('해당 검사 조건');
  expect(summary('unmeasured_pass_miss')).toContain('다른 모델을 지정');
  expect(summary('unmeasured_pass_miss')).toMatch(/담당자가 다시 학습해 다른 모델을 지정/);
  expect(summary('unmeasured_pass_miss')).not.toContain('지정하십시오');
  for (const reason of ['confirmed_pass_miss', 'unmeasured_pass_miss', 'overdue_audit']) {
    expect(summary(reason)).not.toMatch(/예외 사유|담당자 서면 예외 허용/);
    expect(refusalReason(reason)).not.toContain('결과 확인에서 보류 사유');
  }
});

it('다른 중지 사유가 있거나 놓친 불량이 있으면 새 불량 수만 채우라고 하지 않습니다', () => {
  const reentry = 'redesignation_confirmation_required';
  const render = (reason: string, missed = 0, approximateUnits = false, confirmedGood = 0) => {
    const evidence = passEvidenceFromOperating({
      status: 'held',
      reason,
      missRateTarget: 0.05,
      fieldEvidence: { caught: 1, missed, approximateUnits },
      reentryEvidence: {
        since: 100,
        confirmedGood,
        caught: 1,
        missed,
        missRateUpper95: 0.9693877551,
        additionalZeroMissDefectsNeeded: 96,
      },
    })!;
    const total = totalNeed(evidence, evidence.needed);
    if (reason === reentry) expect(total).toBeNull();
    else expect(total).toContain('다른 보류 조건');
    expect(totalNeed({ ...evidence, reentry: undefined }, null)).toContain('다른 보류 조건');
    return renderToStaticMarkup(opened(createElement(ReentryDetails, { evidence })));
  };
  const active = render(reentry);
  expect(active).toContain('양품 0개 · 불량 1개 (1개 막음 · 0개 놓침)');
  expect(active).toContain('놓침 상한 97%');
  expect(active).toContain('불량 96개가 더 필요합니다');
  expect(active).toContain('양품도 확인하십시오');
  const rule =
    '같은 부품으로 묶인 사진에 불량이 한 장이라도 있으면 그 부품은 양품으로 세지 않습니다.';
  const approx = '부품 번호가 없는 사진은 비슷한 것끼리 묶습니다.';
  expect(active).toContain(rule);
  expect(active).not.toContain(approx);
  const grouped = render(reentry, 0, true);
  expect(grouped).toContain(rule);
  expect(grouped).toContain(approx);
  expect(render(reentry, 0, true, 1)).not.toContain('양품도 확인하십시오');
  expect(holdAction(reentry)).toBe('inspections');
  expect(render(reentry, 1)).toContain('1개 놓침');
  for (const held of [
    render(reentry, 1),
    render('unmeasured_pass_miss'),
    render('overdue_audit'),
  ]) {
    expect(held).toContain('같은 조건의 전체 기간과 따로');
    expect(held).not.toContain('96개');
  }
});

it.each([true, false])('근거의 수는 부품이고 평가 표는 사진이라는 것을 한 번 말한다', (noLine) => {
  const evidence = passEvidenceFromOperating({
    status: 'held',
    reason: 'miss_bound_exceeded',
    missRateTarget: 0.05,
    fieldEvidence: { caught: 8, missed: 0 },
  })!;
  const html = renderToStaticMarkup(
    createElement(
      MemoryRouter,
      null,
      createElement(EvidenceDetails, {
        project: { id: 'p' } as Project,
        evidence,
        state: 'held',
        manager: false,
        noLine,
      }),
    ),
  );
  expect(html).toContain('부품 8개');
  expect(html.split('평가 표는 사진으로 셉니다')).toHaveLength(2);
});

/** 앞선 사진 한 장이 사람을 기다려 뒤의 불량이 수에서 빠졌을 때 (R728) */
function counted(waitingForReview: object | null) {
  const evidence = passEvidenceFromOperating({
    modelId: 'm',
    status: 'held',
    reason: 'miss_bound_exceeded',
    missRateTarget: 0.05,
    independentDefects: 2,
    independentMisses: 0,
    fieldEvidence: { caught: 2, missed: 0, waitingForReview },
  })!;
  const project = { id: 'p', task: 'goodbad', activeModelId: 'm', passEvidence: evidence };
  const draw = (node: ReturnType<typeof createElement>) =>
    renderToStaticMarkup(
      createElement(ApiProvider, {
        api: { capabilities: {} } as unknown as Api,
        children: createElement(
          QueryClientProvider,
          { client: new QueryClient() },
          createElement(MemoryRouter, null, node),
        ),
      }),
    );
  return [
    draw(
      createElement(EvidenceDetails, {
        project: project as unknown as Project,
        evidence,
        state: 'held',
        manager: false,
        noLine: false,
      }),
    ),
    draw(
      opened(
        createElement(PassCriterionCard, {
          project: project as unknown as Project,
          modelId: 'm',
          criterion: { minimumDefects: 30, rule: 'held' } as never,
          stale: false,
          conflict: false,
          modelPending: false,
          onCheck: () => Promise.resolve(),
        }),
      ),
    ),
  ];
}

it('사람을 기다리는 사진에서 수가 멈추면 그 카드가 어느 사진인지와 기다리는 수, 가는 길을 한 번 말한다', () => {
  const photo = { runId: 'r', rowId: 4, decisionId: 'r-4' };
  for (const html of counted({ ...photo, returnedFor: 'legacy_history', heldCaught: 101 })) {
    expect(
      html.split(
        '이전 버전의 기록으로는 되돌린 판정을 알 수 없는 사진에서 현장 확인의 집계가 멈췄으며, 이 사진을 판정하면 집계를 기다리는 불량 부품 101개를 차례대로 집계합니다.',
      ),
    ).toHaveLength(2);
    expect(html.split('href="/p/p/operate/inspect/r"')).toHaveLength(2);
  }
  // 서버가 까닭과 수를 주지 않으면 지어내지 않는다.
  for (const html of counted(photo)) {
    expect(html.split('사람의 확인을 기다리는 앞선 사진에서')).toHaveLength(2);
    expect(html).toContain('집계를 기다리는 불량을 차례대로 집계합니다.');
    expect(html).not.toContain('이전 버전');
    expect(html.split('href="/p/p/operate/inspect/r"')).toHaveLength(2);
  }
});

it('기다리는 사진이 없으면 수 옆에 아무 말도 더하지 않는다', () => {
  for (const html of counted(null)) {
    expect(html).toContain('2개');
    expect(html).not.toMatch(/집계가 멈췄으며|operate\/inspect/);
  }
});
