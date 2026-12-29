import { ruleLimit } from './domain/thresholdText';
import { num } from './domain/num';
/** 문자 읽기. 어조는 합니다체이고 용어는 영역·규칙·리더·판독문·전사로 통일한다. */

type Err = string | ((server: string, details?: Record<string, unknown>) => string);

export const readingErrors: Record<string, Err> = {
  ocr_engine_unavailable:
    '서버에 문자 읽기 모델이 설치되어 있지 않아 지금은 읽을 수 없습니다. 관리자에게 설치를 요청하십시오.',
  wrong_task: '문자 읽기 프로젝트에서만 쓸 수 있는 기능입니다.',
  invalid_region: '참조 사진 안에 들어오는 영역 좌표를 확인하십시오.',
  invalid_calibration:
    '정답 사진은 서로 다른 사진이어야 하고, 사진마다 모든 영역의 정답을 입력해야 합니다. 확정 전사와 직접 입력 중 한 가지만 쓰십시오.',
  different_regions: '확정 전사를 만든 리더와 같은 영역·같은 사진 크기를 골라야 합니다.',
  invalid_transcript: '영역마다 1자 이상 256자 이하의 전사를 입력하십시오.',
  invalid_csv:
    '전사 파일의 형식을 확인하십시오. 첫 줄은 photoId,region,text,revision이어야 하고, 사진마다 모든 영역이 있어야 합니다.',
  unsupported_reader:
    '추가 학습은 고정 영역의 한국어 사전학습 리더에서만 할 수 있습니다. 자동 검출 리더, 서버 인식기, 이미 추가 학습한 리더는 쓸 수 없습니다.',
  conflicting_truth: (server, details) =>
    details?.staleDecisionId && server
      ? server
      : '내용이 같은 사진의 확정 전사가 서로 다릅니다. 하나로 맞춘 뒤 다시 시도하십시오.',
  too_many_crops: '한 번에 학습할 수 있는 영역은 4096개까지입니다.',
  different_split:
    '같은 시험 사진으로 평가한 리더만 비교할 수 있습니다. 추가 학습한 리더와 기준 리더를 고르십시오.',
  invalid_models: '서로 다른 리더를 고르십시오.',
  job_finished: '이미 끝난 작업입니다.',
};

export const reading = {
  // 사진과 이름표
  data: {
    title: '사진과 이름표',
    lead: '읽을 부분을 참조 사진에 박스로 그립니다. 같은 카메라와 위치에서 찍은 사진은 같은 자리를 읽습니다.',
    photosHeading: (n: number) => `사진 (${num(n)}장)`,
    empty: '사진을 먼저 올리십시오. 읽을 영역은 사진 한 장(참조 사진)에 그립니다.',
    reference: '참조 사진',
    referenceNote:
      '영역은 이 사진의 픽셀 좌표로 저장되며, 다른 크기의 사진은 읽지 않고 재검으로 보냅니다.',
    pickReference: '참조 사진으로 지정',
    isReference: '참조 사진',
    regionsTitle: '읽을 영역',
    engineTitle: '문자 읽기 모델 설치 필요',
    engineMissing:
      '영역과 규칙은 편집할 수 있습니다. 리더를 만들려면 관리자에게 문자 읽기 모델 설치를 요청하십시오.',
    regionsEmpty: '아직 영역이 없습니다. 사진 위에서 끌어 그리거나 자동 검출을 받아 보십시오.',
    regionLabel: (n: number) => `영역 ${n}`,
    drawHint: '빈 곳을 끌어 영역을 그리고, 영역을 끌어 옮기거나 모서리를 끌어 크기를 바꿉니다.',
    drawKeysTitle: '키보드로 조정하기',
    drawKeys:
      '영역을 고른 뒤 화살표 키로 1픽셀(Shift는 10픽셀) 옮기고, Ctrl+화살표로 오른쪽·아래 경계를 늘이거나 줄이며, Delete로 지웁니다. 오른쪽·아래 경계는 영역에 포함되지 않습니다.',
    stageLabel: '참조 사진 위의 영역 편집',
    coords: (b: [number, number, number, number]) =>
      `왼쪽 ${b[0]}, 위 ${b[1]}, 오른쪽 ${b[2]}, 아래 ${b[3]}`,
    remove: '영역 지우기',
    order: '읽는 순서는 위쪽부터, 같은 높이면 왼쪽부터입니다. 규칙은 이 순서의 영역에 대응합니다.',
    proposals: '자동 검출 제안',
    proposalsLead:
      '글자 줄을 찾아 읽은 결과입니다. 영역으로 채택하기 전까지는 아무것도 바꾸지 않으며, 읽은 글자는 참고용입니다.',
    proposalsAsk: '자동 검출 제안 받기',
    proposalsLoading: '글자 줄을 찾는 중입니다.',
    proposalsNone: '찾은 글자 줄이 없습니다.',
    proposalAdopt: '영역으로 채택',
    proposalRead: (text: string) => `읽은 글자 ${text || '없음'}`,
    proposalAdopted: '채택함',
    next: '다음: 학습',
    needReference: '참조 사진을 먼저 지정하십시오.',
    needRegion: '읽을 영역이 하나 이상 있어야 합니다.',
    ready: (n: number) =>
      `영역 ${num(n)}개와 규칙을 정했습니다. 학습 단계에서 정답을 입력하고 리더를 만듭니다.`,
    draftNote: '리더를 만들기 전까지 영역과 규칙은 이 브라우저에만 임시로 저장됩니다.',
    sizeNote: (w: number, h: number) => `참조 사진 크기 ${w} × ${h} 픽셀`,
    uploadFailed: '사진을 올리지 못했습니다.',
    loadFailed: '사진을 불러오지 못했습니다.',
  },
  // 규칙
  rule: {
    title: '규칙',
    none: '규칙 없음: 읽은 그대로 전사합니다. 자동 판정에는 가장 높은 점수 기준(0.98)이 필요합니다.',
    expected: '기대값',
    expectedHint: '정확히 이 글자여야 합니다. 점수 하한 0.50.',
    pattern: '형식',
    patternHint:
      '@는 영문 대문자 한 자, #은 숫자 한 자, 나머지는 그대로입니다. 예: KA-###### → KA-387614. 점수 하한 0.65.',
    allowed: '허용 문자',
    allowedHint: '이 글자들만 쓸 수 있습니다. 점수 하한 0.95이고 따로 확인에 29건이 필요합니다.',
    length: '글자 수',
    lengthHint: '글자 수가 정확히 같아야 합니다. 점수 하한 0.95이고 따로 확인에 29건이 필요합니다.',
    checksum: '숫자 검증값(체크섬) 확인',
    checksumHint: '숫자 열의 검증값이 맞아야 합니다. 점수 하한 0.50.',
    summary: {
      free: '규칙 없음',
      expected: (v: string) => `기대값 ${v}`,
      pattern: (v: string) => `형식 ${v}`,
      allowed: (v: string) => `허용 문자 ${v}`,
      length: (n: number) => `${n}자`,
      checksum: '숫자 검증값',
    },
    floor: (v: number) => `점수 하한 ${ruleLimit(v, '이상')}`,
    freeFloor:
      '자유 전사는 점수 하한이 가장 높습니다(0.98). 가능하면 형식이나 기대값을 정하십시오.',
  },
  // 만들기
  train: {
    title: '학습',
    lead: '참조 사진의 영역과 규칙, 정답 사진으로 리더를 만듭니다. 정답 사진으로 판정 기준(점수)을 정하고, 다른 사진으로 한 번 더 확인합니다.',
    noDraft: '영역을 먼저 정하십시오.',
    toData: '사진과 이름표로 이동',
    summary: '읽을 영역과 규칙',
    optionsTitle: '읽는 방식',
    detector: '글자 줄 검출',
    recognizer: '글자 인식',
    mobile: '모바일(한국어)',
    server: '서버',
    mobileNote: '한글·영문·숫자. 가볍고 빠릅니다.',
    serverNote: '영문·중문·일문·숫자. 한글은 거의 읽지 못합니다. 느립니다.',
    unavailable: '설치되지 않음',
    detailTitle: '세부 읽기 방식',
    enhanced: '영상 보정',
    enhancedNote:
      '원본·배경 제거·음각 복원 영상을 각각 읽고 가장 확실한 결과를 고릅니다. 기울기도 바로잡습니다.',
    automatic: '매 사진에서 영역 자동 검출',
    automaticNote:
      '사진마다 글자 줄을 찾아 위쪽·왼쪽 순서로 규칙을 대응시킵니다. 찾은 개수가 다르면 재검으로 갑니다. 추가 학습을 할 수 없고, 시험에서 고정 영역보다 재검이 많았습니다.',
    engineMissing:
      '서버에 문자 읽기 모델이 설치되어 있지 않습니다. 설치되기 전에는 리더를 만들 수 없습니다. 관리자에게 설치를 요청하십시오.',
    engineChecking: '서버의 문자 읽기 모델을 확인하는 중입니다.',
    engineTitle: '문자 읽기 모델 설치 상태를 확인하십시오',
    engineUnknown: '문자 읽기 설치 상태를 확인하지 못했습니다. 다시 불러오십시오.',
    pairMissing:
      '선택한 글자 줄 검출기와 인식기를 함께 쓸 수 없습니다. 설치된 조합을 선택하십시오.',
    calibrationTitle: '정답',
    calibrationLead:
      '정답을 가진 사진으로 판정 기준을 정합니다. 사진은 번갈아 기준 선택용과 따로 확인용으로 나뉘며, 같은 사진은 한 번만 쓸 수 있습니다.',
    sourceGroup: '정답을 가져올 곳',
    sourceDirect: '직접 입력',
    sourceTranscripts: '확정한 전사',
    transcriptModel: '확정 전사를 가진 리더',
    transcriptNone:
      '확정 전사가 있는 리더가 없습니다. 먼저 리더를 만들고 결과 화면에서 전사를 확정하십시오.',
    transcriptFailed: '리더 또는 확정 전사를 읽지 못했습니다. 다시 시도하십시오.',
    incomplete: '참조 사진의 모든 영역에 전사가 필요합니다. 결과 화면에서 먼저 확정하십시오.',
    differentRegions: '참조 사진의 크기와 읽기 방식, 영역이 같은 리더를 선택하십시오.',
    available: (name: string, n: number, total: number) =>
      `${name} · 영역 ${total}개 중 ${n}개 전사 확정`,
    transcriptNote:
      '선택한 리더에서 확정한 모든 사진의 전사를 정답으로 씁니다. 영역과 참조 사진 크기가 같아야 합니다.',
    addPhotos: '정답 사진 추가',
    removeAnswer: '뺌',
    pickPhoto: '사진을 선택하십시오',
    pickReader: '리더를 선택하십시오',
    answerFor: (name: string, region: number) => `${name}의 영역 ${region} 정답`,
    answers: (n: number) => `정답 사진 ${num(n)}장`,
    oldAnswers: '이전 초안은 정답을 순서대로 저장했습니다. 사진과 영역별 정답을 확인하십시오.',
    unmatched: (texts: string[]) =>
      `짝이 없는 정답을 필요한 영역에 옮기십시오. ${texts.join(' · ')}`,
    checked: '영역별 정답을 확인했습니다',
    dropUnmatched: '확인을 마치고 짝이 없는 정답 삭제',
    answerHint:
      '정답을 모든 영역에 입력해야 합니다. 많을수록 따로 확인이 확실해집니다. 허용 문자·글자 수 규칙과 자유 전사는 따로 확인에 29건이 필요합니다.',
    problems: {
      no_reference: '참조 사진이 없습니다.',
      no_regions: '읽을 영역이 없습니다.',
      box_outside: '참조 사진 밖으로 나가는 영역이 있습니다. 사진과 이름표에서 고치십시오.',
      no_calibration: '정답 사진이 없습니다.',
      calibration_incomplete: '정답이 빈 영역이 있는 사진이 있습니다.',
    },
    create: '리더 만들기',
    creating: '리더를 만드는 중입니다…',
    createFailed: '리더를 만들지 못했습니다.',
    createdTitle: '리더를 만들었습니다',
    createdActive: (id: string) => `현재 운영 리더는 새로 만든 리더 ${id}입니다.`,
    createdOther: (id: string, active: string) =>
      `리더 ${id} 생성을 마쳤습니다. 운영 리더 ${active}의 지정은 유지됩니다.`,
    createdInactive: (id: string) => `리더 ${id} 생성을 마쳤습니다. 운영 리더가 없습니다.`,
    createdUnknown: (id: string) =>
      `리더 ${id} 생성을 마쳤습니다. 운영 리더는 목록에서 확인하십시오.`,
    createHint: '운영 리더가 없고 지정 권한이 있으면 새 리더를 운영 리더로 지정합니다.',
    keepReader: (id: string) => `새 리더를 만들어도 운영 리더 ${id}의 지정은 유지됩니다.`,
    toResult: '결과 확인으로 이동',
    calibration: {
      title: '영역별 판정 기준',
      region: '영역',
      threshold: '자동 판정 기준(점수)',
      off: '자동 판정 꺼짐',
      on: (v: number) => `점수 ${ruleLimit(v, '초과')} 초과`,
      fit: '기준 선택 사진',
      audit: '따로 확인',
      auditResult: (passed: number, required: number, wrong: number) =>
        `통과 ${num(passed)}건 (필요 ${num(required)}건), 오독 ${num(wrong)}건`,
      offWhy:
        '따로 확인이 모자라거나 오독이 통과해 이 영역의 자동 판정을 껐습니다. 읽은 결과는 모두 재검으로 갑니다. 정답 사진을 더 넣어 새 리더를 만드십시오.',
      allOff:
        '모든 영역의 자동 판정이 꺼졌습니다. 이 리더는 글자를 제시하지만 자동으로 합격시키지 않습니다.',
      note: '오합격이 0임을 보증하지는 않습니다. 현장에서 오독 합격과 재검률을 확인하십시오.',
    },
    readers: {
      title: '리더',
      lead: '리더를 새로 만들어 비교한 뒤 운영 리더를 지정합니다. 운영 기준을 바꿀 때는 기존 리더를 고치지 않고 새로 만듭니다.',
      none: '만든 리더가 없습니다.',
      active: '운영 중',
      use: '운영 리더로 지정',
      using: '지정하는 중…',
      id: (s: string) => `리더 ${s}`,
      results: '결과 보기',
      tuned: (parent: string) => `추가 학습 · 기준 리더 ${parent}`,
      checking: '읽기 방식 확인 중',
      unknown: '읽기 방식을 확인하지 못했습니다.',
      fixed: '고정 영역',
      auto: '자동 검출',
      loading: '리더를 불러오는 중입니다.',
      failed: '리더를 불러오지 못했습니다.',
    },
    tune: {
      readFailed: '추가 학습 상태를 확인하지 못했습니다.',
      title: '추가 학습',
      lead: '확정한 전사로 글자 인식기를 추가로 학습합니다(CPU, 1~30회). 결과는 새 리더로 생기며 운영 리더는 바뀌지 않습니다.',
      parent: '학습할 리더',
      epochs: '학습 횟수',
      start: '추가 학습 시작',
      starting: '시작하는 중…',
      cancel: '중지',
      states: {
        queued: '대기 중입니다.',
        running: '학습하는 중입니다.',
        stopping: '중지하는 중입니다.',
        stopped: '중지했습니다.',
        done: '학습을 마쳤습니다. 리더 목록에 새 리더가 생겼습니다.',
        failed: '학습하지 못했습니다.',
      },
      split:
        '사진은 학습·기준 선택·따로 확인·최종 시험으로 나뉩니다. 내용이 같은 사진은 한 번만 쓰고, 같은 사진의 전사가 다르면 거절합니다. 연속 촬영처럼 거의 같은 사진은 구분하지 못합니다.',
      unsupported: '자동 검출 리더와 서버 인식기, 이미 추가 학습한 리더는 추가 학습할 수 없습니다.',
      missing:
        '문자 읽기 추가 학습 환경이 설치되지 않았습니다. 관리자에게 추가 학습 환경 설치를 요청하십시오.',
      needTranscripts:
        '확정한 전사가 있어야 학습할 수 있습니다. 결과 화면에서 사진마다 전사를 확정하십시오.',
    },
    compare: {
      title: '리더 비교',
      lead: '같은 시험 사진으로 평가한 리더(추가 학습한 리더와 기준 리더)를 비교합니다.',
      pick: '비교할 리더 (두 개 이상)',
      run: '비교',
      crops: '시험 영역 수',
      exact: '문자열 완전 일치',
      charAcc: '문자 정확도',
      note: '추가 학습 전후의 값은 같은 시험 영역에서 잰 것이고 학습에는 쓰지 않았습니다.',
      split: '같은 시험 사진 묶음',
    },
  },
  // 결과 확인
  result: {
    title: '결과 확인',
    lead: '만든 리더가 사진을 어떻게 읽는지 확인하고, 현장에서 쓰기 전에 전사를 확정합니다.',
    noReader: '사용할 리더가 없습니다.',
    noReaderBody: '학습 단계에서 리더를 먼저 만드십시오.',
    toTrain: '학습으로 이동',
    readerTitle: '운영 리더',
    selectedTitle: '검토 중인 리더',
    selectedLead: (active: string) =>
      `지금 확인하는 리더는 운영에 쓰지 않습니다. 현장에서는 리더 ${active}로 계속 검사합니다.`,
    selectReader: '이 리더를 현장에서 쓰려면 학습 화면의 리더 목록에서 지정하십시오.',
    noActive: '현재 운영 리더가 없습니다. 현장에서 쓰려면 학습 화면의 리더 목록에서 지정하십시오.',
    openActive: '운영 리더 결과 보기',
    unavailable: '선택한 리더를 찾을 수 없습니다. 학습 화면에서 리더 목록을 확인하십시오.',
    readerLine: (id: string, detector: string, recognizer: string) =>
      `리더 ${id} · 검출 ${detector} · 인식 ${recognizer}`,
    enhancedOn: '영상 보정 켬',
    enhancedOff: '영상 보정 끔',
    sizeLine: (w: number, h: number) => `참조 사진 ${w} × ${h} 픽셀`,
    autoLine: '매 사진에서 영역을 자동 검출',
    fixedLine: '고정 영역',
    regionRow: (n: number) => `영역 ${n}`,
    thresholdOn: (v: number) => `점수 ${ruleLimit(v, '초과')} 초과면 자동 판정`,
    thresholdOff: '자동 판정 꺼짐 · 읽은 결과는 모두 재검',
    suspended:
      '자동 판정이 꺼진 영역이 있어 이 리더의 합격은 사람이 확인하기 전에 확정되지 않습니다.',
    rulesTitle: '규칙',
    readTitle: '사진 읽기',
    readLead:
      '사진 한 장을 올려 지금 리더가 어떻게 읽는지 봅니다. 결과는 저장하지 않고 사진은 서버에 남기지 않습니다.',
    readPick: '사진 고르기',
    reading: '읽는 중입니다…',
    readFailed: '읽지 못했습니다.',
    verdictTitle: '사진 판정',
    reasons: {
      region_count_changed:
        '찾은 영역 수가 리더의 영역 수와 달라 읽은 결과를 믿을 수 없어 재검으로 보냈습니다.',
      reference_size_changed:
        '사진 크기가 참조 사진과 달라 고정 영역을 쓸 수 없어 재검으로 보냈습니다.',
      ocr_engine_error: '문자 읽기 엔진이 사진을 처리하지 못해 재검으로 보냈습니다.',
    } as Record<string, string>,
    held: '읽은 글자는 모두 규칙에 맞지만 자동 합격이 보류되어 재검으로 판정했습니다. 작업자가 다시 확인하십시오.',
    reasonUnknown: '확인이 필요한 사진이어서 재검으로 보냈습니다.',
    transcriptTitle: '전사 확인',
    transcriptLead:
      '학습 때 입력한 정답을 가져옵니다. 확인한 뒤 확정하고, 수정한 경우에는 임시 저장한 뒤 확정하십시오.',
    transcriptPhoto: '사진',
    transcriptPhotoMissing: '지정한 사진을 찾을 수 없습니다. 사진 목록을 다시 확인하십시오.',
    transcriptPhotoPick: '사진 선택',
    transcriptRegion: (n: number) => `영역 ${n} 전사`,
    draft: '임시 저장',
    accept: '확정',
    saving: '저장하는 중…',
    saved: '임시 저장했습니다.',
    accepted: '확정했습니다.',
    acceptedValue: (texts: string[]) => `확정한 전사: ${texts.join(' · ')}`,
    trainingValue: (texts: string[]) => `학습 때 입력한 정답: ${texts.join(' · ')}`,
    corrected: '학습 때 입력한 정답에서 수정했습니다.',
    draftValue: (texts: string[]) => `임시 저장: ${texts.join(' · ')}`,
    noTranscript: '아직 전사가 없습니다.',
    conflict: '저장된 전사가 바뀌었습니다. 위의 저장 내용과 입력한 전사를 비교하고 선택하십시오.',
    keep: '내 입력 유지 후 계속 편집',
    discard: '내 입력 버리고 저장된 전사 사용',
    unsaved: '저장하지 않은 전사가 있습니다.',
    importTitle: '전사 파일 가져오기',
    importLead:
      '사진마다 모든 영역을 담은 CSV 파일입니다. 아래 서식을 내려받아 정답을 채우면 됩니다. 한 줄이라도 틀리면 전체를 취소하며, 가져온 전사는 확정하기 전에는 정답으로 쓰지 않습니다.',
    importPick: 'CSV 파일 고르기',
    importDone: (n: number) =>
      `사진 ${num(n)}장의 전사를 임시 저장했습니다. 확정하기 전에는 정답으로 쓰지 않습니다.`,
    importTemplate: '현재 사진 목록으로 서식 만들기',
    importTemplateNote: '수정 번호는 지금 서버의 값입니다. 정답을 채워 다시 올리십시오.',
    useTitle: '현장에서 쓰기',
    useLead: '같은 리더를 폴더 검사와 모델 패키지에서 그대로 씁니다.',
    toInspect: '폴더 검사',
    toWatch: '실시간 검사',
    toPackage: '모델 패키지',
    packageNote: '패키지에는 글자 검출기·인식기와 설정, 실행 스크립트(predict.py)가 들어 있습니다.',
  },
  // 읽은 결과 표시
  readings: {
    verdict: { OK: '합격', NG: '불합격', REVIEW: '재검' },
    regionHeading: (n: number) => `영역 ${n}`,
    text: '읽은 글자',
    empty: '읽은 글자 없음',
    confidence: (v: string) => `가장 낮은 문자 점수 ${v}`,
    threshold: (v: number | null) =>
      v === null ? '자동 판정 기준 없음' : `자동 판정 기준 ${ruleLimit(v, '초과')}`,
    weakest: (ch: string, v: string, i: number) => `가장 낮은 문자는 ${i + 1}번째 '${ch}' (${v})`,
    tableLabel: '글자별 확신도',
    char: '글자',
    score: '점수',
    levelWord: { high: '기준 초과', mid: '다소 낮음', low: '낮음' },
    noReadings: '읽은 영역이 없습니다.',
    box: (b: [number, number, number, number]) => `박스 ${b.join(', ')}`,
  },
};
