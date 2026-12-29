/**
 * 라인 응답 시간과 과부하 화면의 문구. 용어는 messages.ts의 용어집을 따른다.
 * 판정하지 않고 바로 보낸 `재검`을 빠른 검사로 읽지 않게 한다: 시간은 판정한 요청만, 나머지는 건수로 적는다.
 * 기록이 빠졌을 수 있으면 언제 왜인지 적고, 그때는 전부 제시간이라는 말도 비율도 전체 수도 쓰지 않는다.
 */
import type { LineResponseGap } from './api/generated';
import type { Miss } from './domain/lineResponse';

const n = (v: number) => v.toLocaleString('ko-KR');

export const lineResponse = {
  title: '라인 응답 시간',
  open: '라인 응답 시간 보기',
  fromModel: '이 값은 한 장씩 따로 잰 시간입니다.',
  /** 라인 연동을 제공하는 버전에서만 앞 문장에 잇는다 */
  fromModelLine: '라인에서 요청이 겹칠 때 제시간에 판정한 비율은 라인 응답 시간에서 확인하십시오.',
  lead: '장비가 보낸 사진을 제시간에 판정했는지 확인합니다. 시간은 서버가 요청을 접수한 때부터 응답을 보낼 때까지이며 사진 전송을 포함합니다.',
  manual: '설명서 보기',
  back: '운영 현황',
  unavailable: '이 서버는 라인 응답 시간을 제공하지 않습니다.',
  loading: '라인 응답 기록을 불러오는 중…',
  period: '기간',
  periods: { 1: '1시간', 24: '24시간', 168: '7일', 720: '30일' } as Record<number, string>,
  range: (from: string, to: string, zone: string) => `${from} ~ ${to} · 현장 시간대 ${zone}`,
  assumed: {
    label: '기한을 보내지 않은 요청에 가정할 기한(초)',
    apply: '적용',
    help: (k: number) =>
      `판정한 요청 ${n(k)}건은 기한을 보내지 않아 이 값으로 늦었는지 셉니다. 기한을 보낸 요청에는 쓰지 않습니다.`,
    invalid: '0보다 크고 60 이하인 초를 소수점 아래 세 자리까지 입력하십시오.',
  },
  count: (v: number) => `${n(v)}건`,
  of: (part: number, all: number) => `전체 요청 ${n(all)}건 중 ${n(part)}건`,
  recorded: (part: number) => `기록된 요청 ${n(part)}건`,
  headline: {
    all: '모든 요청을 제시간에 판정했습니다',
    some: '제시간에 판정하지 못한 요청이 있습니다',
    unknown: '기록이 완전하지 않아 모두 제시간에 판정했는지 알 수 없습니다',
    basisOwn: '요청마다 보낸 기한 기준',
    basisAssumed: (k: number, s: number) =>
      `요청마다 보낸 기한 기준 · 기한이 없는 판정 ${n(k)}건은 ${s.toLocaleString('ko-KR')}초로 가정`,
    onTime: '제시간에 판정',
  },
  recordedOnly: '기록된 요청만 보면 ',
  next: {
    busy: '가장 많은 원인은 겹친 요청입니다. 서버는 사진을 한 번에 한 장씩 판정하므로 카메라의 촬영 시점을 엇갈리게 하거나 사진 간격을 넓히십시오. 라인 키를 더 발급해도 동시에 판정하는 장수는 늘지 않습니다.',
    timeout:
      '가장 많은 원인은 기한 초과입니다. 모델의 한 장 처리 시간과 서버의 다른 작업을 확인하십시오.',
    late: '가장 많은 원인은 늦은 응답입니다. 모델의 한 장 처리 시간, 사진 크기와 네트워크를 확인하십시오.',
    limited:
      '가장 많은 원인은 라인 키의 1분 요청 한도입니다. 장비마다 라인 키를 따로 사용하고 요청 간격을 확인하십시오.',
    failed:
      '가장 많은 원인은 처리 실패나 거절입니다. 요청 기록을 내려받아 실패 사유를 확인하십시오.',
    resent:
      '가장 많은 원인은 재전송입니다. 장비가 답을 받지 못해 같은 요청을 다시 보냈는지 네트워크와 장비의 대기 시간을 확인하십시오.',
  } satisfies Record<Miss, string>,
  results: {
    title: '요청 결과',
    kind: '결과',
    amount: '건수',
    share: '전체 요청 중',
    meaning: '뜻',
    total: '전체 요청',
    rounding:
      '비율은 소수점 아래 첫째 자리로 반올림합니다. 결과별 비율을 더한 값이 전체와 조금 다를 수 있습니다.',
    names: {
      judged: '제시간에 판정',
      late: '늦게 판정',
      busy: '서버가 바빠 재검',
      timeout: '기한 초과',
      limited: '요청 한도 초과',
      failed: '처리 실패·거절',
      resent: '재전송',
    },
    notes: {
      judged: '모델이 사진을 판정해 제시간에 답했습니다. 모델이 재검으로 판단한 사진도 포함합니다.',
      late: '모델의 판정이 기한 뒤에 나갔습니다. 판정으로 세지 않으며 라인은 이 결과를 쓰지 않아야 합니다.',
      busy: '다른 사진을 판정하고 있어 이 사진은 판정하지 않고 바로 재검으로 답했습니다.',
      timeout: '요청 기한 안에 판정을 마치지 못해 재검으로 답했습니다.',
      limited:
        '라인 키의 1분 한도를 넘어 사진을 보기 전에 거절했습니다. 서버가 바빠 재검한 요청과 따로 셉니다.',
      failed: '사진을 처리하지 못했거나 요청을 거절했습니다.',
      resent:
        '같은 요청을 다시 보내 저장된 판정으로 답하거나 거절했습니다. 새로 판정하지 않았습니다.',
    },
  },
  times: {
    title: '판정한 요청의 응답 시간',
    basis: (k: number) =>
      `제시간에 판정한 요청과 늦게 판정한 요청 ${n(k)}건으로 계산합니다. 판정하지 않고 답한 요청의 시간은 넣지 않습니다.`,
    median: '중앙값',
    p95: '95백분위',
    max: '최대',
    spacing: '요청 간격 중앙값',
    few: '표본 부족',
    need: (min: number, now: number) => `판정 ${n(min)}건부터 표시 (현재 ${n(now)}건)`,
    spacingFew: '요청이 적어 계산하지 않음',
    spacingNote: '재전송 제외',
    none: '측정 안 됨',
  },
  overLimit: (line: string, cycle: string, perMinute: string, limit: number, least: string) =>
    `${line}: 가장 바쁜 구간의 평균 요청 간격이 ${cycle}입니다. 이 간격이 이어지면 1분에 ${perMinute}건이 되어 라인 키 하나의 한도 ${n(limit)}건에 들어가지 않습니다. 넘는 요청은 판정하지 않고 거절합니다. 요청 간격을 평균 ${least} 이상으로 넓히십시오.`,
  lines: {
    title: '라인별 결과',
    name: '라인',
    unnamed: (id: string) => `이름 없는 라인 키 ${id}`,
    requests: '요청',
    cycle: '가장 바쁜 구간의 평균 간격',
    lost: '빠진 요청은 어느 라인의 것인지 알 수 없습니다. 이 표에는 기록된 요청만 있습니다.',
  },
  empty: {
    none: {
      title: '아직 기록한 라인 요청이 없습니다',
      body: '장비가 라인 키로 사진을 보내면 응답 시간을 기록합니다. 설치 전에는 재생 도구로 예정한 사진 간격을 시험하십시오.',
    },
    lost: {
      title: '이 기간에 기록된 라인 요청이 없습니다',
      body: '기록이 완전하지 않아 받은 요청이 없었다고 말할 수 없습니다. 위의 안내를 확인하십시오.',
    },
    period: {
      title: '이 기간에 라인 요청이 없습니다',
      body: '더 긴 기간을 선택하거나 장비가 사진을 보내고 있는지 확인하십시오.',
    },
  },
  incomplete: {
    title: '이 기간의 기록이 완전하지 않아 비율과 전체 수를 보이지 않습니다.',
    range: (from: string, to: string) => (from === to ? from : `${from} ~ ${to}`),
    more: (k: number) => `외 ${n(k)}곳`,
    reasons: {
      start: '이때는 아직 기록을 시작하지 않았습니다. 기록을 시작한 뒤의 기간을 선택하십시오.',
      expired: '보관 한도를 넘어 지운 기록입니다. 더 짧은 기간을 선택하십시오.',
      unwritten:
        '답했지만 기록하지 못한 요청이 있습니다. 서버의 저장 공간과 디스크를 확인하십시오.',
      cut: '답을 다 보내기 전에 끊긴 요청이 있습니다. 네트워크와 장비의 대기 시간을 확인하십시오.',
      stopped:
        '서버가 정상으로 종료되지 않아 마지막 기록이 빠졌을 수 있습니다. 전원과 서비스 종료 방법을 확인하십시오.',
      clock:
        '서버의 시계가 뒤로 바뀌어 같은 시각이 두 번 있습니다. 서버의 시간 설정을 확인하십시오.',
      writing:
        '기록을 아직 다 쓰지 못했습니다. 잠시 후 다시 확인하고, 계속되면 서버의 디스크를 확인하십시오.',
    } satisfies Record<LineResponseGap['reason'], string>,
  },
  commissioning: (k: number) => `시운전 요청 ${n(k)}건은 넣지 않았습니다.`,
  retention: (days: number, rows: number) =>
    `기록은 ${n(days)}일, 프로젝트마다 최근 약 ${n(rows)}건까지 보관합니다. 이 화면은 서버가 받은 요청을 셉니다. 부품 수, 게이트웨이가 기한 안에 받은 결과, PLC가 실제로 적용한 결과는 게이트웨이와 PLC의 기록에서 확인하십시오.`,
  download: '요청 기록 내려받기 (CSV)',
  downloadFailed: '요청 기록을 내려받지 못했습니다.',
  fileKind: '라인 응답 기록',
};
