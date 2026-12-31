/**
 * 로그인 뒤 첫 화면(오늘)의 문구. 확인 대기 → 이어하기 → 새 검사 순서로 읽힌다.
 * 검사 유형의 제목은 messages.ts의 `tasks`를 그대로 쓰고, 첫 화면 카드의 한 줄 설명만 여기에 둔다.
 */
import type { TaskKind } from './api/types';
import { num } from './domain/num';

export const home = {
  title: '오늘',
  summaryFailed: '오늘의 검사 현황을 불러오지 못했습니다.',
  summaryUnreachable: '서버에 연결하지 못했습니다. 연결을 확인한 뒤 다시 시도하십시오.',
  summaryCaution:
    '이어하기에는 프로젝트의 진행 상태만 반영합니다. 자동 합격 표시가 없으면 합격 허용으로 판단하지 마십시오.',
  uncounted: '남은 확인 장수와 자동 합격 상태를 확인하지 못했습니다. 자동으로 다시 확인합니다.',
  /** 이번에 읽지 못한 프로젝트: 조금 전에 읽은 내용을 표시한다. 검사가 저장하는 중이거나, 화면의 시간이 모자랐거나,
   * 기록을 정리하는 중일 때 모두 나오므로 까닭을 적지 않는다. */
  readAt: (time: string) => `${time}에 읽은 내용`,
  readAtWhy: (time: string) =>
    `지금 내용을 아직 읽지 못해 ${time}에 읽은 내용을 표시합니다. 자동으로 다시 확인합니다.`,
  heldLocations: (n: number) => `위치를 찾지 못한 불량 사진 ${num(n)}장`,
  heldMinimum: (n: number, minimum: number) =>
    `저장 평가의 불량 사진 ${num(n)}장 · 기준 ${num(minimum)}장 이상`,
  heldUnits: (n: number, minimum: number) =>
    `저장 평가의 독립 불량 ${num(n)}건 · 기준 ${num(minimum)}건 이상`,
  passUnknown: '자동 합격 상태 미확인',
  retrySummary: '다시 읽기',
  readFailed: '오늘 화면의 일부 내용을 불러오지 못했습니다.',
  recent: {
    title: '최근 프로젝트 열기',
    checking: '전체 목록과 다음 할 일을 확인하고 있습니다.',
    ready: '아래에서 다음 할 일을 확인하십시오.',
  },
  /** 서버가 샘플로 표시한 프로젝트의 꼬리표 */
  sampleTag: '샘플',
  sampleTagTitle: '샘플 사진으로 만든 연습용 프로젝트입니다. 지워도 실제 검사에는 영향이 없습니다.',
  leadFirst: '검사 유형을 고르고 프로젝트 이름을 정하십시오. 학습 설정은 자동으로 정해집니다.',

  review: {
    title: '재검 확인',
    count: (n: number) => `재검 ${n.toLocaleString('ko-KR')}장`,
    runAt: (when: string) => `${when} 검사`,
    runUnknown: '시각 기록이 없는 검사',
    latestRun: (shortId: string, count: number, trial: boolean) =>
      `재검이 남은 최근 ${trial ? '비운영 검사' : '운영 검사'} ${num(count)}장부터 확인 (번호 ${shortId})`,
    openingRun: (shortId: string, count: number) =>
      `이 중 ${num(count)}장이 있는 검사부터 확인 (번호 ${shortId})`,
    otherRuns: (n: number) => `다른 검사 ${num(n)}건에도 재검이 남아 있습니다.`,
    open: '확인 시작',
    openAria: (name: string, n: number) => `'${name}' 재검 ${num(n)}장 확인 시작`,
    failed: '일부 프로젝트의 재검 현황을 불러오지 못했습니다.',
  },

  resume: {
    title: '이어하기',
    startInspection: '다음: 검사 시작',
    retrainModel: '다음: 다시 학습',
    lastResult: '최근 검사 결과 보기',
    openProject: '프로젝트 열기',
    projectName: '이름으로 찾기',
    keyword: '이름의 일부를 입력하십시오',
    matches: (count: number, total: number) => `전체 ${num(total)}개 중 ${num(count)}개`,
    noMatch: '일치하는 프로젝트가 없습니다. 다른 이름으로 검색하십시오.',
    empty: '진행 중인 프로젝트가 없습니다. 아래에서 새 프로젝트를 만드십시오.',
    failed: '프로젝트 목록을 불러오지 못했습니다.',
    stale: '프로젝트 목록을 갱신하지 못했습니다. 이름과 역할이 바뀌었을 수 있습니다.',
    showAll: (n: number) => `프로젝트 모두 보기 (${num(n)}개)`,
    showFewer: '프로젝트 목록 접기',
    /** 프로젝트가 지금 어디까지 왔는지에 따라 다음 할 일 */
    next: {
      view: '다음: 사진과 이름표 보기',
      normal: '다음: 양품 이름표 확인',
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
      review_model: '다음: 새 모델 결과 확인',
      retrain_model: '다음: 결과 확인 후 다시 학습',
      open_inspection: '다음: 최근 검사 결과 보기',
      review_inspection: '다음: 확인 대기 사진 확인',
    },
    openAria: (name: string, next: string) => `'${name}' 열기. ${next}`,
    manage: '더보기',
    more: (name: string) => `'${name}' 더보기`,
    loading: '프로젝트별 다음 할 일을 확인하고 있습니다.',
    allListed: '진행 중인 프로젝트는 모두 위 목록에 있습니다.',
  },

  /** 담당자의 자동 합격 목록 */
  pass: {
    title: '자동 합격',
    holds: (n: number) => `자동 합격 보류 · 프로젝트 ${num(n)}개`,
    projects: (n: number) => `프로젝트 ${num(n)}개`,
    result: '근거 보기',
    resultAria: (name: string) => `'${name}' 자동 합격 근거 보기`,
  },

  create: {
    title: '새 프로젝트',
    jump: '새 프로젝트',
    lead: '검사 유형을 고르면 바로 아래에서 이름을 정하고 시작합니다.',
    group: '검사 유형',
    more: '실험용 검사 유형',
    /** 접힘 제목 옆 보조 글씨: 이 서버가 제공하는 실험용 유형의 이름 */
    moreKinds: (titles: string[]) => titles.join(' · '),
    moreNote:
      '아래 유형은 실험용입니다. 결과를 현장 판정에 쓰기 전에 사람이 확인해야 합니다. 설치가 필요한 유형은 선택할 수 없습니다.',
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
    segmentation: '불량이 있는 영역의 모양을 픽셀 단위로 찾습니다.',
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
    `준비된 부품 사진 ${num(n)}장으로 학습과 결과 확인을 연습할 수 있습니다.`,
  sampleChecking: '샘플 제공 여부를 확인하고 있습니다.',
  preparePhotos: '연습용 사진 준비 방법',
  sampleOpening: '샘플을 준비하는 중…',
  sampleFailed: '샘플 프로젝트를 만들지 못했습니다.',

  /** 샘플 프로젝트 안내 (학습 화면과 결과 화면) */
  sampleGuide: {
    title: '샘플 프로젝트',
    /** 다음 할 일은 화면 머리의 안내가 이미 말한다: 샘플이라는 사실과 이름표의 뜻만 더한다 */
    data: '샘플 사진입니다.',
    /** 샘플은 양품/불량 분류 예제이고, 묶어 둔 사진의 이름표는 OK·NG 그대로 둔다. 사진 화면에서 한 번만 안내한다. */
    okNg: 'OK는 양품, NG는 불량입니다.',
    train:
      '양품 12장과 불량 12장에 이름표가 붙어 있습니다. 학습 시작을 누르면 이 서버에서 학습하고, 30초에서 몇 분 뒤 결과 화면으로 넘어갑니다.',
    running: '샘플은 사진이 적어 이 서버에서 30초에서 몇 분 안에 끝납니다.',
    photos: '사진 먼저 보기',
    result:
      '샘플 결과입니다. 내 사진으로 하려면 오늘 화면에서 새 프로젝트를 만드십시오. 샘플 프로젝트는 지워도 다시 만들 수 있습니다.',
    home: '오늘로',
  },
} as const;

/** 서버가 만드는 샘플 프로젝트의 이름 (backend/api/v2/sample_project.py의 NAME) */
export const SAMPLE_PROJECT_NAME = '샘플 · 부품 외관 분류';
