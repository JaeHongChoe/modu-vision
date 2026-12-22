/**
 * 가짜 어댑터가 보여 주는 문구(예시 프로젝트, 예시 결과, 판정 문장). 어조와 용어는 ../../messages.ts와 같다.
 * 실제 백엔드 어댑터는 이 파일을 쓰지 않는다.
 */

import { particle } from '../../domain/josa';

export const fake = {
  sampleName: '나사 양품/불량 예제',
  sampleStatus: (n: number) => `샘플 사진 ${n}장`,
  sampleBadge: '샘플',
  me: '나',
  evidenceChanged: '그 사이 근거가 바뀌었습니다. 화면을 새로 읽었으니 다시 확인하십시오.',
  projects: [
    { name: '2라인 나사 검사', status: '모델 완성 · 어제', badge: '사용 중' },
    { name: '포장 부품 종류', status: '사진 정리 중 · 3일 전', badge: '이어서 진행' },
    { name: '브래킷 찍힘 검출', status: '박스 14/24장 · 11월 24일', badge: '이어서 진행' },
  ],
  /** 검출·영역 분할 실데이터 모양 장면의 예시 프로젝트 (record=dense-*) */
  denseNames: {
    detection: '부품 불량 위치 검출 (예시)',
    segmentation: '세라믹 불량 영역 분할 (예시)',
  },
  taskNotFound: {
    noLabels: '이 프로젝트에는 이름표 칸이 없습니다.',
    noBoxes: '이 프로젝트는 박스를 지정하지 않습니다.',
    noMasks: '이 프로젝트는 마스크를 지정하지 않습니다.',
  },
  deviceNote: 'GPU 1대가 비어 있어 즉시 시작합니다.',
  demoNote: (seconds: number) => `데모이므로 실제 4분 대신 ${seconds}초 만에 완료됩니다.`,
  importError: {
    message: '폴더 `나사_사진`에서 사진을 가져오지 못했습니다.',
    details: [
      '폴더 안의 파일 12개가 모두 사진이 아닙니다 (예: `작업일지.xlsx`, `설명서.pdf`).',
      'HEIC 사진(아이폰)은 아직 지원하지 않습니다. JPG로 변환하여 추가하십시오.',
    ],
  },
  projectBusy:
    '학습 중인 프로젝트는 지울 수 없습니다. 학습이 끝나거나 중지된 뒤 다시 시도하십시오.',
  noModel: '학습을 마친 모델이 없습니다.',
  packageFailed: '이 모델에는 ONNX 파일이 없습니다.',
  duplicateLabel: (name: string) => `'${name}' 이름표가 이미 있습니다.`,
  labelNotEmpty: '사진이 남아 있는 이름표는 삭제할 수 없습니다.',
  sampleFile: (i: number) => `예시 ${i}.jpg`,
  judgedFile: '판정한 사진.jpg',
  wrongFile: (i: number) => `오판정 사진 ${i}`,
  inputFolder: '/srv/공장사진/2라인/오늘',
  outputFolder: '/srv/공장사진/2라인/검사결과',
  counts: {
    bolt: '나사',
    nut: '너트',
    other: '와셔·재검',
    ok: '합격',
    bad: '불합격',
    badLocation: '불량 있음',
    recheck: '재검',
  },
  labels: { good: '양품', bad: '불량', bolt: '나사', nut: '너트', washer: '와셔' },
  classes: { scratch: '긁힘', dent: '찍힘' },
  results: {
    goodbad: {
      headline: (total: number, hit: number) => `시험 사진 ${total}장 중 ${hit}장 정답`,
      detected: (n: number, hit: number) => `불량 ${n}장 중 ${hit}장 검출`,
      missed: (n: number) => `불량 ${n}장 놓침 — 아래에서 확인하십시오.`,
      overcalls: (n: number, rejected: number) => `양품 ${n}장 중 ${rejected}장을 불량으로 오판정`,
      advice: '놓친 불량 사진에서 긁힘이 보이는지 확인하십시오.',
      wrongs: [
        {
          action: '유사 사진 추가',
          reason: '긁힘이 매우 가늘고 빛 반사와 겹쳐 놓쳤습니다.',
        },
        {
          action: '해당 조명의 사진 추가',
          reason: '하단의 그림자를 녹으로 오인했습니다. 조명 조건이 다른 사진입니다.',
        },
      ],
      metrics: [
        { description: '정답 비율', term: '정확도' },
        { description: '불량을 검출한 비율', term: '재현율' },
        { description: '불량 판정 중 실제 불량 비율', term: '정밀도' },
      ],
    },
    goodbadOpen: {
      advice: '불량으로 오판정한 양품 사진의 조명을 확인하십시오.',
    },
    kinds: {
      headline: (total: number, hit: number) => `검증 사진 ${total}장 중 ${hit}장 정답`,
      facts: ['나사와 너트는 대부분 정답 (41장 중 40장)', '와셔 4장 중 2장을 너트로 오판정'],
      advice: '너트로 판정한 와셔 사진의 이름표를 확인하십시오.',
      wrongs: [
        { reason: '검증 사진에서 와셔 4장 중 2장을 너트로 분류했습니다.' },
        { reason: '비스듬히 촬영되어 중앙 구멍이 작게 보여 혼동했습니다.' },
        { reason: '사진이 어둡고 흐려 형태를 판별하지 못했습니다.' },
      ],
      similar: ['와셔 사진 추가', '와셔 사진 추가', '유사 사진 추가'],
      metrics: [
        { description: '정답 비율', term: '정확도' },
        { description: '와셔를 맞힌 비율', term: '와셔 재현율' },
        { description: '나사·너트를 맞힌 비율', term: '평균 재현율' },
      ],
    },
    location: {
      headline: '검증 사진 5장에서 불량 9곳 중 8곳 검출',
      facts: ['찍힘 4곳 모두 검출', '긁힘 5곳 중 1곳 놓침', '불량이 아닌 곳 1곳을 불량으로 오검출'],
      advice: '놓친 긁힘과 잘못 표시한 위치를 확인하십시오.',
      wrongs: [
        {
          truth: '긁힘 1곳',
          ai: '놓침',
          reason: '긁힘이 사진 크기의 1%보다 작아 놓쳤습니다.',
        },
        {
          truth: '불량 없음',
          ai: '긁힘 1곳',
          reason: '볼트 구멍 테두리의 반사를 긁힘으로 오검출했습니다.',
        },
      ],
      similar: '유사 사진 추가',
      metrics: [
        { description: '검출 비율', term: '재현율' },
        { description: '검출 결과 중 정답 비율', term: '정밀도' },
        { description: '박스 겹침 정도', term: 'mAP50' },
      ],
      metricsNote: '박스가 정답과 50% 이상 겹치면 정답으로 집계합니다.',
    },
  },
  resolution: {
    relabel: '양품으로 변경 · 다음 학습에 반영',
    keep: '유지',
    similar: '사진 추가 대기 중 · 사진과 이름표 화면에서 진행',
  },
  judge: {
    ok: { verdict: '합격', reason: '흠집이나 녹이 검출되지 않았습니다.' },
    recheck: { verdict: '재검', reason: '매우 가는 선이 보입니다. 작업자가 다시 확인하십시오.' },
    bad: {
      verdict: '불합격',
      reason: (word: string) => `${word}${particle(word, '이/가')} 검출되었습니다.`,
      fallback: '불량',
    },
    kindsSure: '확실합니다.',
    kindsUnsure: '다소 불확실합니다. 와셔 학습 사진이 부족합니다.',
    unknownKind: '알 수 없음',
    locOk: { verdict: '불량 없음', reason: '찍힘이나 긁힘이 검출되지 않았습니다.' },
    locBad: (n: number) => `불량 ${n}곳`,
    locReason: (types: string) => `${types}${particle(types, '이/가')} 검출되었습니다.`,
    defectWords: {
      crack: '머리 부분의 균열',
      scratch: '몸통의 긁힘',
      rust: '녹',
      thread: '나사산 손상',
      chip: '머리 모서리 파손',
    } as Record<string, string>,
  },
} as const;
