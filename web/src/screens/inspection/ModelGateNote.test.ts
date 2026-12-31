import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { ModelGate } from '../../domain/nextStep';
import { opened } from '../../api/release.fixture';
import { evidence } from '../../messages.evidence';
import { inspection } from '../../messages';
import { operation } from '../../messages.operation';
import { ModelGateLine } from './ModelGateNote';

function line(gate: ModelGate, sorting = false) {
  return renderToStaticMarkup(
    opened(
      createElement(ModelGateLine, {
        gate,
        sorting,
        criterion: { rule: 'stored_evaluation', reason: null },
      }),
    ),
  );
}

describe('검사 시작의 운영 모델 상태', () => {
  it('저장 평가만 통과한 경우 합격 후보를 확인할 사람이 필요하다고 설명한다', () => {
    const status = line('held');
    expect(status).toContain('저장 평가 기준은 충족했습니다.');
    expect(status).toContain('자동 합격은 보류 중이므로 합격 후보도 사람이 확인합니다.');
    expect(status).not.toContain(' · ');
    expect(line(null)).toContain('저장 평가 기준 충족');
  });

  it('검사 금지와 처음부터 학습한 이유를 먼저 표시하며 종류 분류에서는 합격 기준을 빼고 안내한다', () => {
    expect(line('recall')).toContain(inspection.gate.recall);
    expect(line('pretrainedFile', true)).toContain(inspection.gate.pretrainedFile);
    expect(line('pretrainedFile', true)).not.toContain('저장 평가 기준');
    expect(line('scratch')).toContain(evidence.summary.held.scratch_initialization);
    expect(line('scratch', true)).toContain(operation.sorting.scratch);
    expect(line('held', true)).toBe('');
  });

  it('담당자의 기준 변경 사유는 긴 글이어도 별도 줄에 둔다', () => {
    const status = renderToStaticMarkup(
      opened(
        createElement(ModelGateLine, {
          gate: 'held',
          sorting: false,
          criterion: { rule: 'manager_exception', reason: '재검 전량 실시' },
        }),
      ),
    );
    expect(status).toContain(inspection.gate.held);
    expect(status).toContain('담당자 서면 예외 허용');
    expect(status).toContain('저장 평가에 담당자 서면 예외 허용');
    expect(status).toContain('<span class="note-line">변경 사유');
    expect(status).toContain('재검 전량 실시');
  });
});
