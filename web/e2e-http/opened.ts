/**
 * 이번 버전이 닫아 두는 기능(라인 연동, 자동 합격)의 화면 시험은 두 잠금을 연 시험용 서버(web/e2e-line/serve_opened.py)로 돈다.
 * 파일 전체가 그 기능에 관한 것이면 여기에 적고, 한 시험만 그러하면 그 시험에 `{ tag: OPENED }`를 붙인다.
 * 나머지는 모두 제품이 나가는 값 그대로인 서버로 돈다.
 */
export const OPENED = '@opened';
export const OPENED_PREFIX = 'opened';

/** 앞의 일곱은 라인 연동, 뒤의 넷은 자동 합격이 열린 뒤의 화면이다 (저장 평가 기준은 그때만 화면에서 바꾼다). */
export const OPENED_HTTP = [
  'line.spec.ts',
  'line-confirm-click.spec.ts',
  'line-example.spec.ts',
  'line-keys.spec.ts',
  'line-originals.spec.ts',
  'line-response.spec.ts',
  'line-review.spec.ts',
  'criterion-change.spec.ts',
  'criterion-restriction.spec.ts',
  'operation-samples.spec.ts',
  'pass-progress.spec.ts',
];
export const OPENED_TEAM = ['line-resume.spec.ts', 'line-review.spec.ts', 'withdrawn-line.spec.ts'];

/** 연 서버의 값은 이 머리글을 붙인 환경 변수로 넘긴다 (global-setup.ts와 scripts/team-e2e.sh가 적고 shared-test.ts가 읽는다). */
export const OPENED_ENV = 'MV_OPENED__';
