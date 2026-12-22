import { test } from '@playwright/test';
import { Tour } from './tour';
import people from './parts/01-people';
import photos from './parts/02-photos';
import training from './parts/03-training';
import editors from './parts/04-editors';
import inspection from './parts/05-inspection';
import lot from './parts/05b-lot';
import reports from './parts/05c-reports';
import evidence from './parts/06-evidence';
import autopass from './parts/06b-autopass';
import administration from './parts/07-admin';
import states from './parts/08-states';
import help from './parts/09-help';
import followup from './parts/10-followup';
import backup from './parts/10b-backup';
import assistant from './parts/11-assistant';
import more from './parts/12-more';

/** 부분마다 앞 부분의 자료를 이어 쓴다. 한 부분만 돌리려면 -g '03'처럼 고른다. */
for (const [name, walk] of [
  ['01 처음 로그인과 사용자', people],
  ['02 프로젝트와 사진', photos],
  ['03 학습과 결과', training],
  ['04 편집기와 이름표 확인', editors],
  ['05 검사와 라인', inspection],
  ['05b 부품 320개의 확인', lot],
  ['05c 보고서와 표 파일', reports],
  ['06 근거가 쌓인 운영', evidence],
  ['06b 자동 합격이 켜진 운영', autopass],
  ['07 관리', administration],
  ['08 읽는 중·실패·권한 없음', states],
  ['09 도움말과 계정', help],
  ['10 요청·실패·알림', followup],
  ['10b 백업과 복원 점검', backup],
  ['11 도우미', assistant],
  ['12 라인 사진·응답 시간·다른 유형', more],
] as const)
  test(name, async ({ browser }) => {
    test.skip(
      !process.env.MV_TOUR_URL || !!process.env.MV_TOUR_DRIVE,
      'scripts/screen-tour.sh로 돌린다',
    );
    const t = new Tour(browser);
    try {
      await walk(t);
    } finally {
      await t.close();
    }
  });
