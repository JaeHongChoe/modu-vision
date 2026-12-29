import { describe, expect, it } from 'vitest';
import { trainingState as S } from '../messages.trainingState';
import { failureReason, serverSentence } from './trainingFailure';

const RAW = 'RuntimeError: getitune 학습 실패 (종료 코드 1). local_worker.log를 확인하세요.';

describe('학습 실패 까닭', () => {
  it('작업자의 원문은 까닭으로 보이지 않는다', () => {
    expect(serverSentence(RAW)).toBeNull();
    expect(serverSentence('학습 엔진이 오류로 끝났습니다 (종료 코드 1).')).toBeNull();
    expect(serverSentence('Owned worker exited before terminal publication (exit -9)')).toBeNull();
    expect(serverSentence('학습 설정 파일 options.json을 읽지 못했습니다.')).toBeNull();
    expect(serverSentence('작업 폴더를 확인하세요.')).toBeNull();
    expect(serverSentence(null)).toBeNull();
  });

  it('서버가 고객에게 쓴 문장은 그대로 보인다', () => {
    expect(serverSentence('자동 비교는 검사 프로젝트의 기본 학습에서 사용하십시오.')).toBe(
      '자동 비교는 검사 프로젝트의 기본 학습에서 사용하십시오.',
    );
    expect(serverSentence('서버 재시작으로 탐색을 중단했습니다.')).toBe(
      '서버 재시작으로 탐색을 중단했습니다.',
    );
  });

  it('서버의 까닭에 맞는 복구 방법을 알리고, 이미 있는 지시는 한 번만 보인다', () => {
    expect(S.serverReasonNext('이 작업에서 지원하지 않는 모델입니다.', true)).toContain(
      '직접 지정',
    );
    const missing = '학습 기록을 찾을 수 없습니다.';
    expect(S.serverReasonNext(missing, true)).toContain('학습 대기열');
    expect(S.serverReasonNext(missing, false)).toContain('관리자에게');
    expect(S.serverReasonNext('사진 확인을 완료한 뒤 학습하십시오.', true)).toBeNull();
    expect(S.serverReasonNext('설정이 바뀌었습니다.', true)).toContain('학습 설정');
  });

  it('분류하지 못한 원문 실패는 일반 까닭으로, 분류된 실패는 까닭별 문장으로 말한다', () => {
    expect(failureReason({ code: 'unknown', detail: RAW })).toBe(
      '학습이 예상하지 못한 오류로 끝났습니다.',
    );
    expect(failureReason({ code: 'out_of_memory', detail: 'CUDA error: out of memory' })).toBe(
      '학습이 중단되었습니다. 메모리가 부족했을 수 있습니다.',
    );
    expect(failureReason(null)).toBe('학습이 예상하지 못한 오류로 끝났습니다.');
  });
});

it('names a missing training module only for the administrator', () => {
  const failure = { code: 'training_package_missing' as const, detail: '누락된 모듈: anomalib' };
  expect(failureReason(failure, true)).toContain('anomalib');
  expect(failureReason(failure)).not.toContain('anomalib');
});
