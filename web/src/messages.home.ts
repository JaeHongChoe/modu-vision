/**
 * 로그인 뒤 첫 화면(오늘)의 문구. 남은 재검 → 이어하기 → 새 검사 순서로 읽힌다.
 * 검사 유형의 제목은 messages.ts의 `tasks`를 그대로 쓰고, 첫 화면 카드의 한 줄 설명만 여기에 둔다.
 */
import type { TaskKind } from './api/types';

export const home = {
  title: '오늘',
  /** 서버가 샘플로 표시한 프로젝트의 꼬리표 */
  sampleTag: '샘플',
  sampleTagTitle: '샘플 사진으로 만든 연습용 프로젝트입니다. 지워도 실제 검사에는 영향이 없습니다.',
  leadFirst: '검사 유형을 고르고 이름을 정하면 시작합니다. 모델과 설정은 자동으로 지정됩니다.',

  review: {
    title: '재검 확인',
    count: (n: number) => `재검 ${n.toLocaleString('ko-KR')}장`,
    runAt: (when: string) => `${when} 검사`,
    runUnknown: '시각 기록이 없는 검사',
    otherRuns: (n: number) => `다른 검사 ${n}건에도 재검이 남아 있습니다.`,
    open: '확인 시작',
    openAria: (name: string, n: number) => `'${name}' 재검 ${n}장 확인 시작`,
    failed: '일부 프로젝트의 재검 현황을 불러오지 못했습니다.',
  },

  resume: {
    title: '이어하기',
    empty: '진행 중인 프로젝트가 없습니다. 아래에서 새 검사를 시작하십시오.',
    failed: '프로젝트 목록을 불러오지 못했습니다.',
    showAll: (n: number) => `모두 보기 (${n}개)`,
    showFewer: '최근 5개만 보기',
    /** 프로젝트가 지금 어디까지 왔는지에 따라 다음 할 일 */
    next: {
      data: '다음: 사진과 이름표 정리',
      train: '다음: 학습 시작',
      training: '다음: 학습 진행 확인',
      result: '다음: 결과 확인',
    },
    /** 서버 요약(GET /home)의 nextAction */
    action: {
      add_photos: '다음: 사진 추가',
      label_photos: '다음: 이름표 정리',
      train_model: '다음: 학습 시작',
      start_inspection: '다음: 결과 확인 후 검사 시작',
      open_inspection: '다음: 최근 검사 결과 보기',
      review_inspection: '다음: 남은 재검 확인',
    },
    openAria: (name: string, next: string) => `'${name}' 열기. ${next}`,
    manage: '더보기',
    more: (name: string) => `'${name}' 더보기`,
    allListed: '진행 중인 프로젝트는 모두 위 목록에 있습니다.',
  },

  create: {
    title: '새 검사',
    lead: '검사 유형을 고르면 바로 아래에서 이름을 정하고 시작합니다.',
    group: '검사 유형',
    more: '다른 검사 유형',
    moreNote:
      '아래 유형은 실험용입니다. 결과를 현장 판정에 쓰기 전에 사람이 확인해야 합니다. 이 서버에서 실행할 수 없는 유형은 표시하지 않습니다.',
    experimental: '실험용',
    classify: {
      legend: '분류 방식',
      goodbad: '양품과 불량',
      goodbadHelp: '두 가지로 나누고 합격·불합격으로 판정합니다.',
      kinds: '여러 종류',
      kindsHelp: '예: 나사·너트·와셔를 구분합니다.',
    },
    attachedTitle: (title: string) => `${title} 시작`,
  },

  /** 첫 화면 카드의 한 줄 설명 (제목·예시는 tasks와 같다) */
  cards: {
    goodbad: '사진을 양품과 불량, 또는 여러 종류로 분류합니다.',
    kinds: '사진 속 대상의 종류를 분류합니다.',
    location: '불량의 위치를 박스로 검출합니다.',
    segmentation: '결함이 있는 영역의 모양을 픽셀 단위로 찾습니다.',
    anomaly: '불량 사진이 없을 때 양품 사진만으로 평소와 다른 영역을 찾습니다.',
    reading: '사진의 정해진 영역에서 로트 번호나 일련번호를 읽습니다.',
    enhancement: '흐리거나 어두운 사진을 또렷한 사진과 짝지어 복원 모델을 학습합니다.',
  } satisfies Record<TaskKind, string>,
  examples: {
    anomaly: '예: 불량이 드문 신규 부품의 찍힘·이물',
    reading: '예: 제품에 인쇄된 로트 번호',
    enhancement: '예: 흐리게 찍은 부품 사진과 또렷한 사진의 쌍',
  } as Partial<Record<TaskKind, string>>,

  sample: (n: number | string) =>
    `처음이라면 준비된 부품 사진 ${n}장(양품·불량에 이름표가 붙어 있음)으로 학습부터 결과까지 확인할 수 있습니다. 학습은 이 서버에서 30초에서 몇 분 걸립니다.`,
  sampleOpening: '샘플을 준비하는 중…',
  sampleFailed: '샘플 프로젝트를 만들지 못했습니다.',

  /** 샘플 프로젝트 안내 (학습 화면과 결과 화면) */
  sampleGuide: {
    title: '샘플 프로젝트',
    data: '샘플 사진입니다. 이름표를 확인한 뒤 다음: 학습을 누르십시오. 학습은 이 서버에서 30초에서 몇 분 걸립니다.',
    train:
      '양품 12장과 불량 12장에 이름표가 붙어 있습니다. 학습 시작을 누르면 이 서버에서 학습하고, 30초에서 몇 분 뒤 결과 화면으로 넘어갑니다.',
    running: '샘플은 사진이 적어 이 서버에서 30초에서 몇 분 안에 끝납니다.',
    photos: '사진 먼저 보기',
    result:
      '샘플 결과입니다. 내 사진으로 하려면 오늘 화면에서 새 검사를 시작하십시오. 샘플 프로젝트는 지워도 다시 만들 수 있습니다.',
    home: '오늘로',
  },
} as const;

/** 서버가 만드는 샘플 프로젝트의 이름 (backend/api/v2/sample_project.py의 NAME) */
export const SAMPLE_PROJECT_NAME = '샘플 · 부품 외관 분류';
