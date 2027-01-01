/**
 * 화면에 보이는 모든 문구. 어조는 합니다체이고, 버튼·제목은 짧은 명사구로 쓴다.
 * 용어: 양품 / 불량, 합격 / 불합격 / 재검, 학습 / 검증, 정확도, 확신도, 오판정.
 *
 * 용어집 — 같은 것은 한 이름으로만 부른다. 새 문구는 오른쪽 이름을 쓰고, 왼쪽은 쓰지 않는다.
 *   불량 종류      ← 결함 종류, 클래스, 라벨 (분류의 폴더 이름은 이름표). 내보내기·패키지 형식 설명에서만 `클래스(불량 종류)`
 *   박스           ← 상자, 바운딩 박스, bbox (그리는 사각형). 문자 읽기의 읽을 자리는 영역
 *   불량 없음      ← 결함 없음 (사진 상태, 버튼)
 *   이름표 내보내기 ← 라벨 내보내기
 *   결과 확인       ← 확인하고 쓰기 (여정의 넷째 단계: 검증 결과를 보고 모델을 판단하고 운영 모델을 지정하는 곳)
 *   운영           ← 현장 적용 (영역 이름: 지정한 운영 모델로 날마다 검사하고 사람이 확인하는 곳.
 *                  네 묶음은 `현황` · `검사` · `모델` · `결정 기록`. 결과 확인 뒤의 다섯째 칸이며 완료 표시가 없다)
 *   운영 모델       ← 사용할 모델, 사용하는 모델, 사용 중인 모델 (사람이 지정한 모델 하나. 영역 이름은 `운영`)
 *   운영 모델로 지정 ← 사용할 모델로 지정, 이 모델 사용, 모델 바꾸기 (확인 창을 여는 단추는 `운영 모델로 지정…`)
 *   양품 이름표     ← 분류에서 양품으로 볼 이름표 하나. 사진에 붙인 실제 이름은 그대로 쓴다.
 *   판정 기준       ← 합격선, 불합격선, 임계값. 한 문장에서 둘을 함께 말할 때만 `합격으로 보는 기준`과 `불합격으로 보는 기준`.
 *                  이 기준이 없는 모델은 `합격 기준 없음`이라고 쓴다
 *   모델이 합격으로 본 사진 ← 모델이 양품으로 본 사진 (판정은 합격·불합격, 이름표는 양품·불량). 불량을 양품으로 오분류한 수와,
 *                  합격 기준이 없어 이름표만 고르는 모델의 문장은 이름표의 말이므로 `양품으로`를 그대로 쓴다
 *   알림 / 통보     ← 제품의 화면에 보이면 `알림`, 웹훅이나 메일로 제품 밖에 보내면 `통보`
 *   비운영 검사     ← 운영 모델이 아닌 모델로 한 일회 검사 (자동 합격 근거가 되지 않는다)
 *   놓친 불량 / 과검출 ← 문장 안의 미검 / 미검출 / 놓침 / 과검 / 오탈락. 표 머리와 짧은 배지에서만 `미검` / `과검` 허용.
 *                  `미검률`은 담당자 설정의 `놓친 불량 비율 목표` 한 곳에서만 쓴다 (작업 화면은 "놓친 불량")
 *                  놓친 불량은 합격으로 볼 불량 사진(자동 합격 보류 전 판정) 하나뿐이다. 검출·분할의 위치 수는
 *                  `위치를 찾지 못한 불량 사진`으로 따로 부르고 같은 이름 아래 두지 않는다 (missCounts)
 *   불량           ← 결함 (불량 영역 분할, 불량 사진 합성, 작은 불량용 타일 학습)
 *   불량 부품 N개   ← N묶음 (현장 근거의 단위). 놓칠 수 있는 비율 ← 단측 95% 상한 ("95% 신뢰"로 풀어 쓴다)
 *   재검           ← 확인 목록, 확인 필요, 확인할 사진 (사람에게 보낸 사진). 그 목록은 `재검 목록`
 *   재검 장수       ← `재검 N장`만 단독으로 적기. `재검`은 판정 이름이며, 장수에는 아래 이름 중 하나와 분모를 함께 쓴다
 *     처음 재검      검사할 때 재검으로 보낸 사진. 나중에 확정해도 줄지 않는다. ÷ 판정한 사진 = 재검률
 *     확인 대기      ← 재검 대기, 남은 재검, 미확정 재검. 현재 사람이 확정해야 하는 사진 (확정하면 준다). 두 번째 사람의
 *                    동의를 기다리는 합격과 되돌린 사진도 넣는다. 사진 한 장이 `다시 재검 대기`라는 안내는 이 수에 든다는 뜻이다
 *     사람이 확인할 사진  평가 사진에 지금의 판정 기준을 적용해 사람에게 가는 전체. 재검(모델이 확신하지 못한 사진)과 보류한
 *                    합격 후보의 합이고, 전체를 재검이라고 하지 않는다. 문장은 domain/reviewCount만 만든다
 *   사람이 확인할 양  ← 재검 예상량. 재검 + 표본 확인. 예상값이므로 `약`과 근거가 된 사진을 함께 쓴다
 *   자동 판정       ← 기계 판정. 제품이 낸 판정(합격, 불합격, 재검). 사람이 확정하기 전의 값이다
 *   현재 판정       ← 사람의 확정까지 반영한 지금의 판정. 합격·불합격 장수에는 두 기준 중 무엇인지 적는다
 *   모델 판단       ← 제품이 보류하기 전 모델만의 의견(합격 후보 등). 자동 판정과 바꾸어 쓰지 않는다
 *   합격 취소 미완료 ← 취소 미확인, 출하 금지 (합격을 취소했지만 사본이 합격 폴더에 남았거나 수신처의 확인이 없는 상태.
 *                  행의 표시와 경고의 제목. 할 일은 서버의 문장이 말한다)
 *   미처리          ← 판정 결과가 없는 사진. 확인 대기에 넣지 않는다
 *   따로 확인한 불량 ← 독립 불량, 독립 검증 (학습과 따로 둔 검증의 불량)
 *   오늘           ← 처음 화면, 시작 화면 (첫 화면의 이름)
 *   날짜·시각       ← 화면마다 다른 형식. 모두 domain/format의 formatDateTime·formatUnix("2026-12-02 15:07")
 *   번호           ← 화면마다 다른 길이. 줄여 보일 때는 formatShortId(앞 6자리)
 *   학습률         ← 학습 속도 (실험 설정 이름). 무작위 시작값 ← 시드
 *   장치 예약 유지  ← 이전 학습이 끝났는지 확인하지 못해 다른 학습에 장치를 배정하지 않는 상태(uncertain_reservation)
 *   기준 리더      ← 부모 리더 (문자 읽기)
 *   운영 리더      ← 사용 중인 리더 (문자 읽기에서 사람이 지정한 리더 하나. 지정 절차는 운영 모델과 같다)
 *   운영 리더로 지정 ← 사용할 리더로 지정 (리더 목록의 단추)
 *   검사 영역       ← ROI, 관심 영역 (모델이 판정할 곳. 없으면 사진 전체). 그 안에서 뺄 곳은 `제외 영역`
 *   가림           ← 마스크, 마스킹 (학습·판정 전에 회색으로 칠해 모델이 보지 못하게 함. 사유가 있어야 한다)
 * 화면 문장에는 내부 문서의 말(저장소·실측 이력·서버 사유 코드·영문 식별자·이용 허락 URL)을 쓰지 않는다.
 * 한계는 사용자가 기대할 것과 할 일 한 문장으로 쓰고, 부연은 자세히 접힘(Fold)이나 title 속성에 둔다.
 * 화면·도메인·어댑터가 모두 이 파일에서 가져온다. i18n 라이브러리는 쓰지 않는다.
 * 사용자가 입력한 값(프로젝트 이름, 이름표, 파일명)은 여기에 두지 않는다.
 */

import { learningUnchecked, modelFilesNotice } from './messages.designated';
import { inputState } from './messages.inputState';
import { timing } from './messages.timing';
import { formatModelSize } from './domain/format';
import { josa, particle } from './domain/josa';
import { inspectionNeedsPretrained } from './messages.weak';
import { ro } from './messages.access';
import { recheckPart } from './messages.inspect';
import { allowance, durationText, record } from './messages.record';
import { regionReasons } from './messages.region';
import { rotatedPassNotOffered, routingErrors, routingReasons } from './messages.routing';
import { scorePercentText } from './domain/thresholdText';
import { confidencePercent, num } from './domain/num';
import { reviewWords } from './domain/reviewCount';

/**
 * 놓친 불량의 두 수. 모든 화면(모델 목록, 지정 창, 결과 화면, 후보 목록, 보고서)이 이 이름만 쓴다.
 * 분류에서는 ‘불량을 양품으로 오분류’한 수를 먼저 보인다. 재검으로 돌린 사진도 포함한다.
 * 놓친 불량: 판정 기준에서 합격 후보가 된 불량 사진 (자동 합격 보류 전 판정).
 * 위치를 찾지 못한 불량 사진: 검출·분할만 따로 세는 둘째 수. 같은 이름 아래 두지 않는다.
 */
export const missCounts = {
  missed: '놓친 불량',
  missedPhotos: (n: number) => `놓친 불량 ${n.toLocaleString('ko-KR')}장`,
  locations: '위치를 찾지 못한 불량 사진',
  locationsPhotos: (n: number) => `위치를 찾지 못한 불량 사진 ${n.toLocaleString('ko-KR')}장`,
  /** 표 칸과 목록 줄의 짧은 이름 */
  locationsShort: (n: number) => `위치 못 찾음 ${num(n)}장`,
  locationsNote:
    '놓친 불량은 합격 후보가 된 불량 사진입니다. 위치를 찾지 못한 불량 사진에는 불합격이나 재검으로 보냈어도 정답 위치를 못 찾은 사진이 포함됩니다. 같은 사진이 두 항목에 모두 들어갈 수 있으므로 합산하지 마십시오.',
} as const;

/** 비교 결론의 장수. 불량 장수를 알면 분모로 함께 적는다. */
const ofDefects = (n: number, defects: number | null) =>
  defects === null ? `${num(n)}장` : `불량 ${num(defects)}장 중 ${num(n)}장`;

/** 표의 모델을 일부만 견준 결론은 문장마다 그 범위를 적는다. */
const amongModels = (compared: number | null) =>
  compared === null ? '' : `이 ${num(compared)}개 모델 중 `;

/** 사진·파일 수의 천 단위 구분 (2,016장) */
const kn = (n: number) => n.toLocaleString('ko-KR');

/** 합격 폴더에 남은 사본의 수를 지금의 수로 말할 수 없는 때, 그 수를 적을 자리마다 쓰는 말 */
const copiesCounting = '사본 수 확인 중';

/** 합격 취소의 두 경고 (domain/withdrawal.ts). 경고의 문장은 서버가 보내고, 여기에는 화면의 짧은 말만 둔다. */
export const withdrawal = {
  earlier: '이전 조회에서 받은 안내입니다.',
  /** 행의 표시이자 경고의 제목 */
  mark: '합격 취소 미완료',
  /** 서버가 알 수 없다고 한 때: 경고가 없어도 이상이 없다고 읽지 않게 한다 */
  unknown: '합격 취소가 모두 완료되었는지 확인할 수 없습니다.',
  /** 서버의 답이 잇달아 사본의 수와 목록이 맞지 않는 때. 답은 왔으므로 읽지 못했다고 하지 않는다. */
  unsettled:
    '합격 폴더에 남아 있을 수 있는 사본의 수를 확인하지 못했습니다. 다시 확인하고 있습니다.',
  /** 답은 맞지만 사본이 첫 목록에 다 실리지 않아 수를 정할 수 없는 때. 다시 물어도 달라지지 않으므로 확인 중이라고 하지 않는다. */
  firstList:
    '합격 폴더에 남아 있을 수 있는 사본의 수는 첫 목록만으로 알 수 없습니다. 운영 현황에서 ‘다음 목록 보기’로 나머지 사본을 확인하십시오.',
  /** 같은 때에 다음 목록까지 모두 읽어 더 누를 단추가 없는 때. 화면이 스스로 다시 읽는다 (WITHDRAWAL_READ_MS). */
  everyList:
    '합격 폴더에 남아 있을 수 있는 사본의 수는 목록을 모두 읽어도 알 수 없습니다. 화면이 30초마다 다시 확인합니다.',
  /** 프로젝트 전체의 첫 답을 기다리는 동안. 경고가 없다고도 끝났다고도 하지 않는다. */
  waiting: '합격 취소가 완료되었는지 확인하고 있습니다.',
  /** 프로젝트의 틀에 있는 경고의 제목. 개수는 서버가 말한 때만 적고, null은 그 수를 지금의 수로 말할 수 없는 때이다. */
  project: (copies: number | null) =>
    [
      '합격 취소 미완료',
      '프로젝트 전체',
      copies === null ? copiesCounting : copies > 0 && `사본 ${copies.toLocaleString('ko-KR')}개`,
    ]
      .filter(Boolean)
      .join(' · '),
  /** 제목에 수를 적지 않는 때, 운영 현황의 사본 알림에서 그 수를 적을 자리. */
  counting: `합격 취소 미완료 · ${copiesCounting}`,
  toStatus: '운영 현황 보기',
  /** 연 검사에 딸린 한 줄. 번호는 이 창에서 방금 취소한 사진이다. */
  ofRun: (photos: string[]) =>
    '이 검사에 합격 취소가 완료되지 않은 사진이 있습니다.' +
    (photos.length ? ` 방금 취소한 사진: ${photos.join(', ')}` : ''),
  /** 쓰기의 답만 있고 서버의 다음 답이 아직 없는 때. 사본이 어디에 남았는지는 말하지 않는다. */
  justNow: (what: '사진' | '라인 사진', photos: string[], copy: boolean, notice: boolean) =>
    [
      photos.length > 0 && `방금 취소한 ${what}: ${photos.join(', ')}.`,
      copy && '사본이 합격 폴더에 남아 있는지 확인하고 있습니다.',
      notice && '수신처에 취소가 전달되었는지 확인하고 있습니다.',
    ]
      .filter(Boolean)
      .join(' '),
  /** 접힌 목록의 제목 옆. 수는 센 때의 것이므로 시각과 함께만 적는다. */
  among: (photos: number) => `합격 취소 미완료 ${photos.toLocaleString('ko-KR')}장`,
  amongAt: (time: string) => `${time} 기준`,
  amongCounting: '합격 취소 미완료 · 확인 중',
  /** 대기 사진 중에 있는지는 모르고 검사에 있는 것만 아는 때 */
  amongRun: '이 검사에 합격 취소 미완료 사진 있음',
  amongFailed: '합격 취소 미완료 사진 수를 확인하지 못했습니다.',
  readFailed: '합격 취소의 경고를 확인하지 못했습니다.',
} as const;

const photoFormats = 'PNG, JPEG, BMP, TIFF, WebP';
export const photoPreparation = {
  unsupported_depth:
    '채널당 8비트를 초과합니다. 장비의 밝기 범위를 확인한 뒤 학습과 검사에 같은 기준으로 변환한 8비트 사진을 사용하십시오.',
  multiple_frames:
    '한 파일에 사진이 여러 장 있습니다. 모든 사진을 한 장씩 나누어 저장한 뒤 다시 시도하십시오.',
} as const;

export const common = {
  loading: '불러오는 중…',
  cancelled: '취소했습니다.',
  close: '닫기',
  soon: '준비 중',
  cancel: '취소',
  back: '이전',
  retry: '다시 시도',
  home: '오늘로',
  photoCount: (n: number) => `${num(n)}장`,
  /** 서버에 아직 없는 기능의 이름 뒤에 붙는 문장 */
  notAvailable: (what: string) => `${what}${particle(what, '은/는')} 준비 중입니다.`,
  /** 준비 중인 기능의 버튼 이름 */
  buttonSoon: (label: string) => `${label} · 준비 중`,
  serverUnreachable: '서버에 연결하지 못했습니다. 잠시 후 다시 시도하십시오.',
  serverFailed: '서버가 요청을 처리하지 못했습니다.',
  /** 서버가 까닭 없이 보내는 문장. 실패 화면에서는 보이지 않는다 */
  requestFailed: '요청을 처리하지 못했습니다.',
  loadFailedTitle: '불러오지 못했습니다',
  loadFailedAdvice: '다시 시도하십시오. 계속되면 관리자에게 알리십시오.',
  projectLoadFailed: '프로젝트를 불러오지 못했습니다.',
  projectNotFound: '프로젝트를 찾을 수 없습니다.',
  jobNotFound: '학습 작업을 찾을 수 없습니다.',
  labelNotFound: '이름표를 찾을 수 없습니다.',
  photoNotFound: '사진을 찾을 수 없습니다.',
  inspectionNotFound: '검사를 찾을 수 없습니다.',
} as const;

const filesUnreadable =
  '모델 파일을 읽을 수 없습니다. 이 모델로는 검사할 수 없습니다. 모델을 다시 학습하거나 백업에서 복원하십시오.';

/** 서버 오류 code → 화면 문장. 문장을 정할 수 없는 경우(이름 목록 등)는 서버 문장을 받는 함수로 둔다. */
export const errors = {
  byCode: {
    ...routingErrors,
    designation_forbidden: '관리자 또는 프로젝트 소유자만 운영 모델을 지정할 수 있습니다.',
    model_not_designated:
      '현재 운영 모델과 다른 모델로는 실시간 검사를 할 수 없습니다. 결과 확인의 ‘운영 모델로 지정…’이나 운영 → 모델에서 운영 모델을 지정한 뒤 다시 시작하십시오.',
    designation_changed: (_server: string, details?: Record<string, unknown>) =>
      details?.setting === 'normal'
        ? '확인하는 동안 양품 이름표가 바뀌었습니다. 창을 닫고 지정할 모델의 평가 결과를 다시 확인하십시오.'
        : '확인하는 동안 운영 모델이 바뀌었습니다. 창을 닫고 다시 확인하십시오.',
    claim_release_forbidden:
      '다른 사람이 맡은 확인은 프로젝트 담당자나 관리자만 풀 수 있습니다. 맡은 사람에게 해제를 요청하십시오.',
    training_running:
      '이 변경은 학습이 끝나거나 중지된 뒤에 할 수 있습니다. 사진과 이름표 편집은 학습 중에도 됩니다.',
    upload_quota: (_server: string, details?: Record<string, unknown>) =>
      allowance.upload(
        typeof details?.retryAfterSeconds === 'number' ? details.retryAfterSeconds : null,
        typeof details?.windowSeconds === 'number' && details.windowSeconds > 0
          ? allowance.window(details.windowSeconds)
          : undefined,
      ),
    job_quota: allowance.jobs,
    different_split: (_server: string, details?: Record<string, unknown>) =>
      details?.legacyModel ? record.compare.legacy : record.compare.notComparable,
    no_test_photos: record.noTestPhotos,
    import_running:
      '사진 가져오기가 진행 중이어서 지금은 변경할 수 없습니다. 가져오기가 끝난 뒤 다시 시도하십시오.',
    label_exists: '같은 이름의 이름표가 이미 있습니다. 다른 이름을 입력하십시오.',
    label_folder_conflict:
      '지정한 이름표와 다른 폴더에 있는 사진이 있습니다. 사진이 있는 폴더를 확인하십시오.',
    ambiguous_label: '같게 보이는 이름표가 있습니다. 사진과 이름표에서 한쪽의 이름을 바꾸십시오.',
    label_not_empty:
      '사진이 있는 이름표는 삭제할 수 없습니다. 사진을 다른 이름표로 옮긴 뒤 삭제하십시오.',
    model_not_ready: (_server: string, details?: Record<string, unknown>) =>
      details?.filesUnreadable
        ? filesUnreadable
        : '학습을 마친 모델이 없습니다. 먼저 학습을 진행하십시오.',
    model_stale: '학습 후 사진이 바뀌어 결과를 다시 계산할 수 없습니다. 다시 학습하십시오.',
    dataset_changed: '학습 후 사진이 바뀌었습니다. 다시 학습하십시오.',
    job_finished: '이미 끝난 작업입니다.',
    duplicate_changed: '사진이나 이름표가 바뀌었습니다. 중복 사진 목록을 다시 불러오십시오.',
    duplicate_labels: '이름표가 서로 다릅니다. 남길 사진을 한 쌍씩 정하십시오.',
    defect_folder:
      '불량 폴더의 사진을 한꺼번에 양품으로 지정할 수 없습니다. 양품 폴더만 따로 선택하십시오.',
    import_cancelled: '사진 가져오기를 중지했습니다.',
    import_not_finished: '사진 가져오기가 아직 끝나지 않았습니다. 잠시 후 다시 시도하십시오.',
    // details.evaluationPhoto: 학습할 때가 아니라 끝난 모델을 다시 평가할 때 대조에 실패한 사진의 이름
    photo_integrity: (_server: string, details?: Record<string, unknown>) =>
      typeof details?.evaluationPhoto === 'string'
        ? details.changed === 'original'
          ? `서버에 보관한 사진 원본이 없거나 내용이 달라 결과를 계산할 수 없습니다: ${details.evaluationPhoto}. 관리자에게 사진 폴더 확인과 재색인을 요청하십시오.`
          : `학습 후 사진이 없어졌거나 바뀌어 결과를 다시 계산할 수 없습니다: ${details.evaluationPhoto}. 다시 학습하십시오.`
        : '서버에 보관한 사진 원본이 없거나 내용이 달라 학습할 수 없습니다. 관리자에게 사진 폴더 확인과 재색인을 요청하십시오.',
    project_open: '다른 화면에서 열려 있는 프로젝트이므로 삭제할 수 없습니다.',
    project_outside_root: '서버 프로젝트 폴더 밖에 있는 프로젝트이므로 여기서 삭제할 수 없습니다.',
    state_unreadable: '프로젝트의 사진 기록을 읽을 수 없습니다. 관리자에게 문의하십시오.',
    forbidden: '관리자만 할 수 있는 작업입니다.',
    revision_changed: '확인한 뒤 프로젝트가 바뀌었습니다. 내용을 다시 확인하십시오.',
    idempotency_conflict: '같은 업로드를 다른 사진으로 다시 보냈습니다. 폴더를 다시 선택하십시오.',
    invalid_path: '파일 경로가 올바르지 않습니다. 폴더를 다시 선택하십시오.',
    invalid_label: (server: string, details?: Record<string, unknown>) => {
      // 지금 서버: details.label에 거절한 이름, 규칙은 "제어 문자 없이 1~100자" (한글·공백·/ + # 허용).
      // 이전 서버만 문장에서 이름을 읽고 / \ : 를 짚는다.
      const given = details?.label;
      if (typeof given === 'string') {
        const shown = given.trim()
          ? [...given]
              .map((c) => (c.charCodeAt(0) < 32 || c.charCodeAt(0) === 127 ? '·' : c))
              .join('')
          : '';
        return shown
          ? `이름표 '${shown}'은 쓸 수 없습니다. 이름표는 1~100자이고 줄바꿈 같은 제어 문자를 쓸 수 없습니다. 원본 파일(YOLO는 classes.txt나 data.yaml, COCO는 categories)의 그 이름을 고친 뒤 다시 가져오십시오. 클래스 번호를 그대로 두면 박스는 바뀌지 않습니다.`
          : '빈 이름표는 쓸 수 없습니다. 원본 파일의 클래스 이름을 채운 뒤 다시 가져오십시오.';
      }
      const m = /이름표입니다: (['"])(.*)\1\./.exec(server);
      const name = m?.[2];
      if (!name) return '이름표 이름을 확인하십시오.';
      const bad = [...new Set([...name].filter((c) => '/\\:'.includes(c)))];
      return bad.length
        ? `이름표 '${name}'에 쓸 수 없는 글자 ${bad.map((c) => `'${c}'`).join(' ')}가 있어 가져오지 않았습니다. 원본 파일(YOLO는 classes.txt나 data.yaml, COCO는 categories)의 그 이름에서 / \\ : 를 빼거나 -로 바꾼 뒤 다시 가져오십시오. 클래스 번호를 그대로 두면 박스는 바뀌지 않습니다.`
        : `이름표 '${name}'은 쓸 수 없습니다. 비어 있지 않게, 점으로 시작하지 않게, 정해진 길이 안으로 바꾼 뒤 다시 시도하십시오.`;
    },
    invalid_role: (server: string) =>
      server.includes('위치')
        ? '불량 위치가 표시된 사진은 양품으로 옮길 수 없습니다.'
        : '양품 또는 불량을 선택하십시오.',
    invalid_box: '박스의 종류와 위치를 확인하십시오.',
    no_files: '보낼 사진이 없습니다. 사진을 선택하십시오.',
    no_images: `가져올 수 있는 사진이 없습니다. ${photoFormats} 형식의 사진을 선택하십시오.`,
    ...photoPreparation,
    unreadable: '사진을 열 수 없습니다. 손상되지 않은 이미지 파일인지 확인하십시오.',
    too_large: (_server: string, details?: Record<string, unknown>) =>
      details?.scope === 'upload'
        ? '사진과 이름표, 전송 정보를 합친 묶음이 256 MiB를 넘습니다. 사진만 가져올 때는 사진 수를 줄여 나누어 올리고, 이름표와 함께 가져오는 큰 자료는 서버에 등록한 폴더로 가져오십시오.'
        : details?.scope === 'labels'
          ? '이름표 파일의 합계가 256 MiB를 넘습니다. 사진과 이름표의 짝을 맞춰 폴더를 나누십시오.'
          : '사진이 너무 큽니다. 50 MiB 이하의 사진을 사용하십시오.',
    not_available: '이 검사 유형에서는 아직 제공하지 않는 기능입니다.',
    engine_unavailable: '서버에 학습 환경이 준비되어 있지 않습니다. 관리자에게 문의하십시오.',
    engine_error: '모델이 이 사진을 판정하지 못했습니다. 다른 사진으로 다시 시도하십시오.',
    record_file_in_use:
      '다른 프로그램이 이 프로젝트의 기록 파일을 사용하고 있어 지금 읽거나 저장할 수 없습니다. 잠시 후 다시 시도하십시오. 계속되면 관리자가 서버에서 이 파일을 사용하는 프로그램을 확인하십시오.',
    evaluation_files_changed:
      '평가 중 모델 파일이 바뀌어 결과를 저장하지 않았습니다. 파일을 확인한 뒤 다시 평가하십시오.',
    evaluation_not_made:
      '평가를 완료하지 못했습니다. 이전 평가가 있으면 그대로 유지됩니다. 다시 평가하십시오. 계속되면 관리자가 서버 로그를 확인하십시오.',
    model_description_conflict:
      '다른 곳에서 모델 이름이나 메모를 수정했습니다. 최신 값을 확인하십시오.',
    revision_conflict:
      '다른 곳에서 먼저 바뀌었습니다. 최신 내용을 다시 불러온 뒤 확인하고 다시 시도하십시오.',
    revision_required: '화면을 새로 고쳐 사진을 다시 연 뒤 저장하십시오.',
    project_changed:
      '다른 곳에서 프로젝트가 먼저 바뀌어 저장하지 않았습니다. 최신 내용을 다시 불러온 뒤 다시 시도하십시오.',
    second_check_value:
      '두 사람 확인은 사용하지 않거나 모든 합격에 사용하는 것만 설정할 수 있습니다. 설정 화면에서 둘 중 하나를 고르십시오.',
    invalid_mask_class: '마스크의 불량 종류를 확인하십시오. 불량 종류는 254개까지입니다.',
    invalid_mask: '마스크의 좌표나 도형이 올바르지 않습니다. 사진 안에서 다시 그리십시오.',
    not_enough_groups:
      '서로 다른 검증·시험 사진이 부족합니다. 서로 다른 사진의 마스크를 더 확인하십시오.',
    invalid_labelme: (server: string, details?: Record<string, unknown>) => {
      const given = details?.relativePath;
      const name = typeof given === 'string' ? given : server.split(': ').at(-1);
      return `LabelMe 파일과 사진이 맞지 않습니다. 사진과 JSON이 같은 폴더에 짝으로 있는지, 사진 크기와 좌표가 맞는지 확인하십시오. 서버는 묶음 전체를 받지 않았습니다. 지적된 파일의 짝을 바로잡거나 그 짝을 뺀 뒤 다시 올리십시오.${name && name !== server ? ` (${name})` : ''}`;
    },
    inspection_active:
      '진행 중인 검사가 있어 지금은 할 수 없습니다. 검사를 중지하거나 끝난 뒤 다시 시도하십시오.',
    already_decided:
      '확인 대기 중인 사진만 확정할 수 있습니다. 이미 확정되었을 수 있으니 최신 상태를 확인하십시오.',
    invalid_decision: '확정할 수 없는 판정입니다. 다시 선택하십시오.',
    inspection_policy_changed:
      '검사 모델이나 판정 기준이 바뀌었습니다. 현재 모델과 기준을 확인한 뒤 다시 시작하십시오.',
    threshold_evaluation_failed:
      '새 기준으로 검증 결과를 확인할 수 없어 변경 사항을 저장하지 않았습니다. 모델의 평가 자료와 서버 저장 공간, 쓰기 권한을 확인하십시오.',
    criterion_changed:
      '자동 합격 기준이나 근거가 바뀌었습니다. 저장 평가와 현장 확인 결과를 확인한 뒤 다시 입력하십시오.',
    policy_changed:
      '판정 기준이 다른 곳에서 바뀌었습니다. 최신 내용을 다시 불러왔으니 확인한 뒤 다시 시도하십시오.',
    normal_label_required: '사진과 이름표에서 양품 이름표를 먼저 지정하십시오.',
    normal_label_changed:
      '양품 이름표가 학습 당시와 다릅니다. 이름표를 확인하거나 다시 학습하십시오.',
    limitation_changed:
      '자동 합격 보류 설정이 다른 곳에서 바뀌었습니다. 최신 내용을 다시 불러왔으니 확인한 뒤 다시 시도하십시오.',
    no_decision: '되돌릴 확정이 없습니다. 이미 되돌려졌을 수 있으니 최신 상태를 확인하십시오.',
    processing_failed:
      '처리하지 못한 사진은 합격으로 확정할 수 없습니다. 불합격으로 확정하거나 재검으로 두십시오.',
    memory_unknown:
      'GPU의 남은 메모리를 확인하지 못했습니다. 잠시 후 다시 시도하고, 계속되면 관리자에게 문의하십시오.',
    mask_unreviewed:
      '확인하지 않은 사진의 마스크는 내보낼 수 없습니다. 마스크를 확인하고 저장한 뒤 다시 시도하십시오.',
    labelme_too_complex:
      '마스크가 너무 복잡해 LabelMe 파일로 내보낼 수 없습니다. 마스크 PNG와 불량 종류 순서를 함께 저장하십시오.',
    run_active: '검사가 끝난 뒤에 복사할 수 있습니다.',
    invalid_class_folder: '폴더 이름으로 쓸 수 없는 종류 이름이 있어 복사하지 못했습니다.',
    graph_unavailable:
      '이 모델은 내보낼 수 없습니다. 모델 파일이 없거나 이 모델 종류는 내보낼 수 없습니다. 다시 학습한 뒤 시도하십시오.',
    'http-401': '로그인이 만료되었습니다. 다시 로그인하십시오.',
    'http-403': '이 작업을 할 권한이 없습니다.',
  } as Record<string, string | ((server: string, details?: Record<string, unknown>) => string)>,
  /** 학습 준비 상태의 이유 (서버 code) */
  readiness: {
    not_enough_good_groups:
      '학습용과 기준 설정용으로 나눌 양품 사진이 부족합니다. 서로 다른 부품의 양품 사진을 더 추가하십시오.',
    not_enough_reviewed: '학습하려면 사진을 10장 이상 확인해야 합니다.',
    no_defect_boxes: '학습하려면 확인한 사진 중 불량 박스가 있는 사진이 한 장 이상 필요합니다.',
    not_enough_masks:
      '학습하려면 사진을 10장 이상 확인하고 불량 영역을 칠한 사진이 한 장 이상 필요합니다.',
  } as Record<string, string>,
  /** 서버가 경고에 붙이는 code → 화면 문장 (code가 있으면 서버 문장을 읽지 않는다) */
  warningCodes: {
    no_defect_validation:
      '불량 사진이 없어 판정 기준을 실제 불량으로 확인할 수 없습니다. 불량 사진은 선택 사항이지만, 추가하면 기준을 확인할 수 있습니다.',
    no_valid_defect_scores:
      '검증 사진에 불량이 없어 판정 기준을 실제 불량으로 확인하지 못했습니다.',
  } as Record<string, string>,
  /** 서버가 code 없이 보내는 안내 문장 → 화면 용어 (이전 서버) */
  notices: {
    '실제 불량으로 검증하지 못했습니다.':
      '불량 사진이 없어 판정 기준을 실제 불량으로 확인할 수 없습니다. 불량 사진은 선택 사항이지만, 추가하면 기준을 확인할 수 있습니다.',
    '실제 불량 점수로 검증하지 못했습니다.':
      '검증 사진에 불량이 없어 판정 기준을 실제 불량으로 확인하지 못했습니다.',
  } as Record<string, string>,
} as const;

export const app = {
  skipToMain: '본문으로 건너뛰기',
  brandLink: '모두비전 오늘로',
  brandLinkProject: (name: string) => `모두비전 오늘로 · 현재 프로젝트: ${name}`,
  brandName: '모두비전',
  accountMenu: (username: string) => `계정 메뉴 (${username})`,
  themeLabel: { auto: '시스템 설정', light: '밝게', dark: '어둡게' },
  themeButton: (label: string) => `화면 밝기: ${label}. 누르면 바뀝니다.`,
  notFoundTitle: '화면을 찾을 수 없습니다',
  notFoundLead:
    '주소가 잘못되었거나 삭제된 프로젝트입니다. 오늘 화면의 이어하기에서 다시 여십시오.',
  crashTitle: '화면을 표시하지 못했습니다',
  crashBody:
    '화면을 다시 불러온 뒤 마지막 작업이 저장됐는지 확인하십시오. 같은 문제가 계속되면 오류 상세 정보를 관리자에게 알려 주십시오.',
  crashDetails: '오류 상세 정보',
  reload: '다시 불러오기',
  journeyNav: '진행 단계',
  steps: {
    start: '오늘',
    data: '사진과 이름표',
    train: '학습',
    result: '결과 확인',
    operate: '운영',
  },
  /** 좁은 화면의 여정 막대에 남기는 짧은 이름 */
  stepsShort: {
    start: '오늘',
    data: '사진',
    train: '학습',
    result: '결과',
    operate: '운영',
  },
  stepRunning: '(진행 중)',
  stepDone: '(완료)',
  stepProgress: '진행',
} as const;

export const tasks = {
  goodbad: {
    title: '양품/불량 분류',
    desc: '양품과 불량을 두 가지로 분류합니다.',
    example: '예: 나사의 긁힘·녹 여부',
  },
  kinds: {
    title: '종류 분류',
    desc: '사진 속 대상의 종류를 분류합니다.',
    example: '예: 나사·너트·와셔 구분',
  },
  anomaly: {
    title: '양품 사진으로 이상 영역 찾기',
    desc: '양품 사진을 바탕으로 새 사진에서 평소와 다른 영역을 찾습니다.',
    example:
      '양품과 불량을 충분히 모았다면 양품/불량 분류를, 불량 사진이 적거나 없다면 이 작업을 선택하십시오.',
  },
  location: {
    title: '불량 위치 검출',
    desc: '불량의 위치를 박스로 검출합니다.',
    example: '예: 브래킷의 찍힘·긁힘 위치',
  },
  segmentation: {
    title: '불량 영역 분할',
    desc: '불량이 있는 영역의 모양을 픽셀 단위로 찾습니다.',
    example: '예: 세라믹의 균열·휨 영역',
  },
  reading: {
    title: '문자 읽기',
    desc: '사진의 정해진 영역에서 로트 번호나 일련번호를 읽고 규칙과 맞는지 확인합니다.',
    example: '예: 제품에 인쇄된 KA-387614 형식의 로트 번호',
  },
  enhancement: {
    title: '사진 복원',
    desc: '같은 장면의 복원할 사진과 기준 사진을 짝지어 복원 모델을 학습합니다. 복원한 사진은 파생 사진으로 표시됩니다.',
    example: '예: 흐리거나 어둡게 찍은 부품 사진과 또렷한 사진의 쌍',
  },
} as const;
export const defaultProjectName = (title: string, month: number, day: number) =>
  `${title} ${month}월 ${day}일`;

export const start = {
  eyebrow: '새 프로젝트',
  title: '검사 유형 선택',
  lead: '검사 유형을 하나 선택하십시오. 모델과 설정은 자동으로 지정됩니다.',
  taskGroup: '검사 유형',
  nameLabel: '프로젝트 이름',
  namePlaceholder: '예: 2라인 나사 검사',
  nameHintNoTask: '검사 유형을 먼저 선택하십시오.',
  nameHint: (name: string) => `비워 두면 '${name}'${particle(name, '으로/로')} 저장됩니다.`,
  create: '프로젝트 만들기',
  creating: '만드는 중…',
  createFailed: '프로젝트를 생성하지 못했습니다. 잠시 후 다시 시도하십시오.',
  recent: '최근 프로젝트',
  recentEmpty: '프로젝트가 없습니다.',
  recentFailed: '최근 프로젝트를 불러오지 못했습니다.',
  rename: '이름 변경',
  renameAria: (name: string) => `'${name}' 이름 변경`,
  renameInputAria: (name: string) => `'${name}'의 새 이름`,
  save: '저장',
  renamed: (name: string) => `프로젝트 이름을 '${name}'${particle(name, '으로/로')} 변경했습니다.`,
  renameFailed: '프로젝트 이름을 변경하지 못했습니다.',
  delete: '삭제',
  deleteAria: (name: string) => `'${name}' 삭제`,
  deleteTitle: (name: string) => `프로젝트 '${name}'${particle(name, '을/를')} 삭제하시겠습니까?`,
  deleteBody: '이 프로젝트의 사진과 모델이 서버에서 영구적으로 삭제되며 복구할 수 없습니다.',
  deleteConfirm: '영구 삭제',
  deleted: (name: string, photos: number, models: number) =>
    `프로젝트 '${name}'${particle(name, '을/를')} 삭제했습니다. (사진 ${num(photos)}장, 모델 ${num(models)}개)`,
  deleteFailed: '프로젝트를 삭제하지 못했습니다.',
  sampleTitle: '샘플로 시작',
  sampleReady: (n: number | string) =>
    `나사 사진 ${num(n)}장이 준비되어 있습니다. 네 단계를 처음부터 끝까지 확인할 수 있습니다.`,
  sampleSoon: '샘플 프로젝트는 제공하지 않습니다. 보유한 사진 폴더로 새 프로젝트를 시작하십시오.',
  sampleButton: '샘플로 시작',
} as const;

export const data = {
  labelOrder: {
    title: '추천 순서',
    loading: '확인할 사진의 순서를 계산하고 있습니다.',
    ready: '모델의 판정과 사진의 차이를 참고해 미확인 사진을 먼저 표시합니다.',
    empty: '추천할 사진이 없습니다.',
  },
  linkedMissing: '요청한 사진을 찾을 수 없습니다. 프로젝트에서 제외한 사진인지 확인하십시오.',
  allPhotos: '프로젝트 사진 전체 보기',
  importPreview: '사진 가져오기 미리 보기',
  labelPreview: '추가할 사진의 이름표 확인',
  folderConflictTitle: '폴더 이름 확인',
  folderConflicts: (count: number, conflicts: number) =>
    `사진 ${num(count)}장 중 ${num(conflicts)}장은 상위 폴더와 하위 폴더의 이름표가 다릅니다. 아래 사진은 이름표 없이 가져옵니다. 사진을 확인한 뒤 알맞은 칸으로 옮기십시오.`,
  importConflictPhotos: (count: number) => `${num(count)}장 가져오기`,
  labelTarget: (name: string, count: number) =>
    `선택한 사진 ${num(count)}장에 ‘${name}’ 이름표를 붙입니다. 다른 이름표의 사진이 섞여 있지 않은지 확인하십시오.`,
  labelConflicts: (name: string, count: number) =>
    `사진 ${num(count)}장의 폴더 이름이 ‘${name}’과 다릅니다. 사진 전체에 ‘${name}’ 이름표를 붙일 수 없습니다.`,
  conflictPhotos: '다른 이름표가 있는 경로 보기',
  labelSplit: '아래와 같이 폴더별로 이름표를 붙일 수 있습니다.',
  labelCount: (name: string, count: number) => `‘${name}’ ${num(count)}장`,
  labelByFolder: '폴더별로 나누어 추가',
  labelAll: (name: string, count: number) => `${num(count)}장을 ‘${name}’에 추가`,
  labelRetry: '이름표가 섞이지 않도록 같은 이름표를 붙일 사진만 있는 폴더를 선택하십시오.',
  labelRepick: '다른 폴더 선택',
  importFileCount: (count: number) => `선택한 파일 ${num(count)}개`,
  importPhotosCount: (photos: number, skipped: number) =>
    `가져올 사진 ${num(photos)}장 · 제외할 파일 ${num(skipped)}개`,
  folderConflict: (count: number) =>
    `양품과 불량 폴더에 모두 속한 사진 ${num(count)}장은 이름표 없이 가져옵니다. 사진을 한 장씩 확인하십시오.`,
  onlyGood: (count: number) =>
    `폴더 이름으로 양품 ${num(count)}장을 알아보았습니다. 모두 양품인지 확인한 뒤 가져오십시오.`,
  onlyDefect: (count: number) =>
    `폴더 이름으로 불량 ${num(count)}장을 알아보았습니다. 판정 기준 설정과 시험에만 씁니다.`,
  importAllDefect: '이 사진 전체를 불량으로 가져오기',
  anomalyImportHint:
    '폴더 이름으로 양품과 불량을 구분할 수 없어 이름표 없이 가져옵니다. 사진이 모두 양품일 때만 전체를 양품으로 지정하십시오.',
  segmentationMixed:
    '불량 폴더가 있어 전체를 양품으로 지정할 수 없습니다. 사진을 가져온 뒤 불량 영역을 표시하거나 양품을 확인하십시오.',
  segmentationImportHint:
    '양품 폴더는 따로 선택해 전체를 양품으로 지정하십시오. 해당 사진은 불량 없음으로 확인됩니다. LabelMe 파일이 있으면 이름표를 미리 보고 가져옵니다.',
  confirmImport: '가져오기',
  importAllGood: '이 사진 전체를 양품으로 가져오기',
  normalNeeded: '양품/불량 분류 · 양품 이름표 지정 필요',
  normalPending: '양품 이름표 저장 중',
  classificationConflict: (count: number, changed: boolean, label?: string) =>
    `${changed ? '다른 편집자가 사진을 수정했습니다. ' : ''}보관한 변경 사항 · 사진 ${num(count)}장 · ${label ? `‘${label}’ 지정` : '이름표 지우기'}`,
  reselectLabelMove:
    '선택한 사진이나 이름표가 현재 목록에 없습니다. 변경을 취소하고 다시 선택하십시오.',
  retryLabelMove: '이름표 다시 저장',
  dismissLabelMove: '변경 취소',
  title: '사진과 이름표',
  leadLocation:
    "사진을 추가한 뒤 사진마다 불량 위치에 박스를 그리십시오. 불량이 없는 사진은 '불량 없음'으로 확인합니다. 학습하려면 사진을 10장 이상 확인하고 그중 한 장 이상에 불량 박스를 그려야 합니다.",
  /** 분류(양품/불량·종류) 화면의 첫 안내. 사진을 옮기는 방법은 사진을 선택했을 때 선택 막대에서 안내한다. */
  leadClassify:
    '사진 폴더를 선택하십시오. 하위 폴더 이름으로 이름표를 만듭니다. 가져온 뒤 이름표 옆의 이름 변경에서 바꿀 수 있습니다.',
  /** 사진을 가져온 뒤의 분류 안내 */
  leadFirstLabel:
    '‘이름표 추가’를 눌러 사진을 구분할 이름표를 만드십시오. 사진을 선택한 뒤 해당 이름표로 옮기십시오.',
  leadSecondLabel:
    '학습하려면 이름표가 2개 이상 필요합니다. ‘이름표 추가’를 눌러 다른 종류의 이름표를 만드십시오.',
  emptyTitle: '사진 폴더를 여기에 끌어다 놓으십시오',
  emptyBody: `${photoFormats} 형식을 지원합니다. 파일당 한 장, 채널당 8비트 이하여야 합니다.`,
  treeLabel: '폴더 예시',
  pickFolder: '폴더 선택',
  privacy: '사진은 사내 서버에만 저장됩니다.',
  privacyShort: '사내 서버에만 저장',
  errorTitle: '사진을 읽지 못했습니다',
  renameTitle: '이름을 바꿔야 가져올 수 있습니다',
  pickOther: '다른 폴더 선택',
  tree: {
    anomaly: ['부품_사진/', '├ good/', '└ defect/'],
    location: ['브래킷_사진/', '├ IMG_0001.jpg', '└ …'],
    kinds: ['부품_사진/', '├ 나사/', '├ 너트/', '└ 와셔/'],
    goodbad: ['나사_사진/', '├ 양품/', '└ 불량/'],
  },
} as const;

export const lightbox = {
  position: (i: number, n: number) => `${num(i)} / ${num(n)}`,
  /** 맡은 요청을 열었을 때: 요청의 순서가 아니라 자료 안에서의 번호임을 밝힌다 */
  inData: (position: string) => `전체 사진 ${position}`,
  close: '크게 보기 닫기',
  prev: '이전 사진',
  next: '다음 사진',
  help: '← → 이전·다음 사진 · Esc 닫기',
  select: '선택',
  moveTo: (name: string) => `${name}${particle(name, '으로/로')} 이동`,
  zoom: (file: string) => `${file} 크게 보기`,
} as const;

export const upload = {
  emptyFolder: '선택한 폴더에 파일이 없습니다. 사진이 있는 폴더를 선택하십시오.',
  unreadableFolder:
    '선택한 폴더를 읽을 수 없습니다. 폴더의 읽기 권한을 확인한 뒤 다시 선택하십시오.',
  regionLabel: '사진 업로드',
  running: '사진 업로드 중',
  count: (done: number, total: number | string) => `${num(done)} / ${num(total)}장`,
  cancel: '업로드 취소',
  progressLabel: '업로드 진행',
  current: '보내는 중:',
  preparing: '파일을 확인하는 중입니다.',
  checking: '보낸 사진을 서버가 확인하고 목록에 넣는 중입니다. 사진이 많을수록 오래 걸립니다.',
  failedSoFar: (n: number) => `실패 ${num(n)}개`,
  keepOpen: '업로드가 끝날 때까지 이 화면을 닫지 마십시오. 화면을 떠나면 업로드가 취소됩니다.',
  cancelledTitle: '업로드를 취소했습니다.',
  cancelledBody: (n: number) =>
    n > 0
      ? `취소 전에 올라간 사진 ${num(n)}장은 프로젝트에 남아 있습니다.`
      : '추가된 사진은 없습니다.',
  cancelChecking: '취소 전에 저장된 사진이 있는지 확인하고 있습니다.',
  cancelUnknown:
    '취소 전에 저장된 사진이 있는지 확인하지 못했습니다. 이어서 저장된 사진이 있을 수 있으니 사진 목록에서 확인하십시오.',
  /** 저장된 것을 아는 사진과, 그 밖에 더 저장되었는지 모르는 묶음이 함께 있다 */
  cancelPartly: (n: number) =>
    `취소 전에 올라간 사진 ${num(n)}장은 프로젝트에 남아 있습니다. 더 저장된 사진이 있는지는 확인하지 못했으니 사진 목록에서 확인하십시오.`,
  cancelledAgain: '취소한 업로드의 사진을 다시 선택하셨습니다.',
  /** 일부만 보낸 경우의 결과 한 줄 (바로 아래에 다시 보내기) */
  partialSummary: (added: number, failed: number) =>
    `${num(added)}장 추가 완료 · ${num(failed)}장 전송 실패`,
  unchecked: (n: number) => `저장 여부를 확인할 파일 ${num(n)}개`,
  checkFiles: '확인할 파일 보기',
  failedList: '실패한 파일 보기',
  openingBoard: '가져온 사진을 이름표별로 불러오고 있습니다.',
  interrupted: '서비스 연결이 끊겨 사진 가져오기를 완료하지 못했습니다.',
  interruptedUnknown: '서비스 연결이 끊겨 보낸 사진이 저장되었는지 확인하지 못했습니다.',
  receivedFiles: '저장이 확인된 파일',
  noReceivedFiles: '저장이 확인된 파일이 없습니다.',
  resendFiles: '다시 보낼 파일',
  continuing: '같은 사진을 다시 선택하셨습니다. 접수 내역을 확인하고 남은 사진을 이어서 보냅니다.',
  good: '양품',
  byFolder: '폴더별 이름표로',
  withoutLabel: '이름표 없이',
  toLabel: (name: string) => `‘${name}’${particle(name, '으로/로')}`,
  /** 이름과 크기, 시각이 같은 사진을 다시 골랐다. 내용을 견주는 동안에는 같다고도 다르다고도 하지 않는다. */
  comparing:
    '새로 선택한 사진을 앞서 보낸 사진과 비교하고 있습니다. 8초가 지나면 비교가 끝나기 전에도 새로 보낼 수 있습니다.',
  comparingStill:
    '새로 선택한 사진 중 아직 비교하지 못한 파일이 있습니다. 비교를 계속하고 있습니다.',
  cannotCompare: '새로 선택한 사진 중 앞서 보낸 사진과 비교하지 못한 파일이 있습니다.',
  duplicateRisk: '새로 보내면 중복될 수 있습니다.',
  /** 앞의 전송은 답을 잃었고, 이어서 보낸 것만 서버가 받지 않았다 */
  continueRefused: (reason: string) => `이어서 보내기를 서버가 받지 않았습니다. ${reason}`,
  earlierUnknown:
    '앞서 보낸 사진이 저장되었는지는 확인하지 못했습니다. 사진 목록에서 확인하십시오.',
  changedLabel: '앞서 선택한 이름표와 다른 이름표를 선택하셨습니다.',
  changedFiles: '앞서 보내던 폴더나 파일이 달라졌습니다.',
  changedSettings: '가져오기 설정이나 양품 기준이 바뀌었습니다.',
  remaining: (dest: string, n: number) => `${dest} 올리던 사진 ${num(n)}장이 남아 있습니다.`,
  savedUnder: (dest: string, n: number) =>
    `${dest} 이미 저장한 ${num(n)}장은 그대로 남습니다. 이름표를 바꾸려면 사진을 옮기십시오.`,
  checkEarlier: '앞서 보낸 사진의 접수 내역을 확인하고 있습니다.',
  stillUnknown:
    '앞서 보낸 사진 가운데 저장 여부를 확인하지 못한 사진이 있습니다. 새로 보내면 중복될 수 있습니다.',
  previousDrop: (dest: string) => `${dest} 이어서 보내기`,
  newDrop: (dest: string, n: number) => `앞선 전송을 그만두고 ${dest} ${num(n)}장 보내기`,
  allStored: '모두 저장되어 다시 보낼 사진이 없습니다.',
  checkAndRetry: '저장 여부 확인 후 다시 보내기',
  skippedTitle: (n: number) => `가져오지 않은 파일 ${num(n)}개 — 파일마다 이유를 적었습니다`,
  retryFailed: (n: number) => `실패한 ${num(n)}장 다시 보내기`,
  dismiss: '닫기',
  done: (n: number, skipped?: number, unlabeled?: number) =>
    `사진 ${num(n)}장을 가져왔습니다.` +
    (skipped ? ` (가져오지 않은 파일 ${num(skipped)}개)` : '') +
    (unlabeled ? ` 이름표 없는 사진 ${num(unlabeled)}장은 '이름표 없음' 칸에 있습니다.` : ''),
  doneLabel: (name: string, n: number, skipped?: number) =>
    `'${name}'에 사진 ${num(n)}장을 추가했습니다.` +
    (skipped ? ` (가져오지 않은 파일 ${num(skipped)}개)` : ''),
} as const;

export const board = {
  checkDuplicates: '중복 확인',
  duplicateCount: (n: number) => `중복 ${num(n)}쌍`,
  markedNone: (position: number) => `${num(position)}번 사진을 불량 없음으로 표시했습니다.`,
  moved: (n: number, name: string) => `이름표 변경 완료 · ${name} · 사진 ${num(n)}장`,
  movedUnlabeled: (n: number) => `${num(n)}장의 이름표를 해제했습니다.`,
  summaryLabel: '사진 수',
  summaryTotal: (n: number) => `전체 ${num(n)}장`,
  summaryFiltered: (n: number) => `검색 결과 ${num(n)}장`,
  binAria: (name: string, n: number) => `${name} 칸, 사진 ${num(n)}장`,
  selectedIn: (n: number) => `${num(n)}장 선택`,
  selectBin: '전체 선택',
  unselectBin: '선택 해제',
  selectBinAria: (name: string) => `'${name}' 칸 사진 전체 선택`,
  unselectBinAria: (name: string) => `'${name}' 칸 선택 해제`,
  shownOf: (shown: number, total: number) => `${num(total)}장 중 ${num(shown)}장 표시`,
  showMore: (n: number) => `${num(n)}장 더 보기`,
  showAll: (n: number) => `모두 보기 (${num(n)}장)`,
  selectHelp:
    '사진을 누르면 선택됩니다. Shift를 누른 채 누르면 범위를 선택합니다. 두 번 누르거나 돋보기를 누르면 크게 봅니다.',
  notYet: '아직 학습할 수 없습니다: ',
  moving: (done: number, total: number) => `이동 중… ${num(done)} / ${num(total)}장`,
  movingAria: '사진 이동 진행',
  refreshed: '응답이 끊겨 사진 목록을 다시 읽었습니다. 변경 내용을 확인하십시오.',
  /** 답도 목록도 받지 못한 작업. 되었다고도 실패했다고도 말하지 않는다. */
  outcomeUnknown: {
    move: '사진의 이름표가 바뀌었는지 확인하지 못했습니다. 사진 목록을 다시 읽어 확인하십시오.',
    remove: '사진이 삭제되었는지 확인하지 못했습니다. 사진 목록을 다시 읽어 확인하십시오.',
    exclude: '사진이 제외되었는지 확인하지 못했습니다. 사진 목록을 다시 읽어 확인하십시오.',
    restore: '제외한 사진이 되돌아왔는지 확인하지 못했습니다. 사진 목록을 다시 읽어 확인하십시오.',
    purge: '사진이 영구 삭제되었는지 확인하지 못했습니다. 사진 목록을 다시 읽어 확인하십시오.',
  },
  /** 서버가 받아들였고 그 뒤의 목록만 읽지 못했다 */
  listUnread: '변경은 저장되었으나 사진 목록을 새로 읽지 못했습니다. 사진 목록을 다시 읽으십시오.',
  readList: '사진 목록 다시 읽기',
  listStillUnread: '사진 목록을 읽지 못했습니다. 다시 읽으십시오.',
  readingList: '사진 목록을 읽는 중…',
  listRead: '사진 목록을 다시 읽었습니다. 변경 내용을 확인하십시오.',
  moveFailed: '사진을 이동하지 못했습니다.',
  dedupeDone: (n: number) => `중복 사진 ${num(n)}장을 삭제했습니다.`,
  dedupeFailed: '중복 사진을 삭제하지 못했습니다.',
  labelCreated: (name: string) => `'${name}' 이름표를 생성했습니다. 사진을 이동하십시오.`,
  labelCreateFailed: '이름표를 생성하지 못했습니다.',
  labelRenamed: (from: string, to: string) =>
    `'${from}' 이름표를 '${to}'${particle(to, '으로/로')} 변경했습니다.`,
  labelRenameFailed: '이름을 변경하지 못했습니다.',
  labelDeleted: (name: string) => `'${name}' 이름표를 삭제했습니다.`,
  labelDeleteFailed: '이름표를 삭제하지 못했습니다.',
  addMoreTitle: '사진 추가',
  addMoreHint: '폴더나 사진을 여기에 끌어다 놓아도 됩니다',
  pickFolder: '폴더 선택',
  unlabeled: '이름표 없음',
  rename: '이름 변경',
  renameAria: (name: string) => `'${name}' 이름 변경`,
  renameInputAria: (name: string) => `'${name}'의 새 이름`,
  delete: '삭제',
  deleteAria: (name: string) => `'${name}' 삭제`,
  save: '저장',
  cancel: '취소',
  moveSelected: (n: number) => `선택한 ${num(n)}장 이동`,
  duplicateFlag: '중복',
  duplicateAria: ', 중복 의심',
  more: (n: number) => `+${num(n)}장`,
  allLabeled: '모든 사진에 이름표가 있습니다.',
  dropHint: '사진을 이 칸으로 끌어다 놓거나, 선택한 후 이동하십시오.',
  newLabelName: '새 이름표 이름',
  newLabelPlaceholder: '예: 흠집',
  firstGoodLabel: '예: 양품',
  firstLabelAction: '첫 이름표 추가',
  secondLabelAction: '두 번째 이름표 추가',
  enterLabel: '새 이름표의 이름을 입력하십시오.',
  add: '추가',
  addLabel: '+ 이름표 추가',
  addLabelSoon:
    '이름표 추가는 준비 중입니다. 이름표 폴더를 추가하면 폴더 이름이 이름표로 지정됩니다.',
  checks: '자동 점검',
  checksClear: '현재 사진과 이름표에서 학습을 막는 문제를 찾지 못했습니다.',
  /** 이상 영역: 실제 불량으로 판정 기준을 확인할 수 있는지 (학습 가능 여부인 자동 점검과 다르다) */
  criteriaCheck: '판정 기준 확인',
  normalTitle: '양품 이름표',
  normalNeedsLabels: '사진에 붙일 이름표를 만든 뒤 양품에 해당하는 이름표를 지정하십시오.',
  normalBody:
    '양품에 해당하는 이름표를 지정하면 판정 결과가 합격 / 불합격 / 재검으로 표시되고, 이름표에 색이 적용됩니다.',
  normalNone: '지정 안 함',
  normalLegacy: '이름으로 자동 구분',
  normalLegacyHint: '사진이 있는 이름표 중 이름으로 양품을 구분합니다.',
  normalLegacyNames: (names: string[]) =>
    `다음 학습에서 양품으로 볼 이름표는 ${names.map((n) => '‘' + n + '’').join(', ')}입니다.`,
  normalLegacyEmpty: '현재 사진으로 학습하면 양품에 해당하는 이름표가 없어 종류만 분류합니다.',
  normalLegacyStop: '자동 구분을 끄고 종류만 분류',
  normalSet: (name: string) => `‘${name}’${particle(name, '이/가')} 양품 이름표입니다.`,
  normalRequired: '양품 이름표를 지정할 때까지 사진을 재검으로 보냅니다.',
  normalUnset: '지정하지 않으면 모델이 판단한 이름표만 표시되며 합격 / 불합격은 표시되지 않습니다.',
  /** 학습 전에 한 번 묻는다 (양품/불량 분류인데 양품 이름표가 없을 때) */
  normalAsk: '어느 이름표가 양품입니까?',
  normalAskRest: '나머지 이름표는 모두 불량으로 봅니다.',
  /** 이름이 양품처럼 보이는 이름표가 하나일 때의 제안. 확인하기 전에는 저장하지 않는다 */
  normalSuggest: (name: string) =>
    `이름으로 보아 ‘${name}’${particle(name, '을/를')} 제안합니다. 사진이 양품인지 확인한 뒤 누르십시오.`,
  normalChoice: (name: string, photos: number) => `${name} · ${num(photos)}장`,
  normalAskChanged:
    '그사이 이름표나 설정이 바뀌어 저장하지 않았습니다. 지금의 이름표와 사진 수를 보고 다시 고르십시오.',
  normalAskPick: '이름표 선택',
  normalAskSave: '양품으로 지정',
  normalAskKinds: '종류 분류로 변경…',
  changeToKinds: '종류만 분류하도록 변경합니다. 새 검사에서는 합격과 불합격을 판정하지 않습니다.',
  normalAsked: (name: string, others: string[]) =>
    `양품은 ‘${name}’, 불량은 ${
      others.length > 4
        ? `나머지 이름표 ${num(others.length)}개`
        : others.map((o) => '‘' + o + '’').join(', ')
    }입니다. 틀리면 양품 이름표에서 바꾸십시오.`,
  normalAskManager:
    '양품 이름표가 없어 이대로 학습하면 합격과 불합격을 판정하지 않습니다. 프로젝트 담당자에게 지정을 요청하십시오.',
  normalReading: '저장된 모델 평가를 읽고 있습니다. 평가가 많으면 시간이 걸릴 수 있습니다.',
  normalSaving: '양품 이름표를 저장하고 있습니다.',
  normalConflict: '다른 곳에서 프로젝트 설정을 변경했습니다. 양품 이름표를 다시 확인하십시오.',
  normalFailed: '양품 이름표를 지정하지 못했습니다.',
  normalConfirm: '양품 이름표를 변경하시겠습니까?',
  normalSave: '양품 이름표 변경',
  normalChange: (from: string | null, to: string | null, legacy = false) =>
    (legacy
      ? '이름에 따른 자동 구분을 끄고 ' +
        (to
          ? `‘${to}’${particle(to, '을/를')} 양품 이름표로 지정합니다. `
          : '양품 이름표를 지정하지 않습니다. ')
      : `양품 이름표를 ${from ? `‘${from}’에서` : '지정 안 함에서'} ${to ? `‘${to}’${particle(to, '으로/로')}` : '지정 안 함으로'} 변경합니다. `) +
    (to
      ? '새 검사에는 변경한 양품 이름표를 적용하며 다른 종류는 모두 불량으로 봅니다. 학습한 종류에 이 이름표가 없으면 합격과 불합격을 판정하지 않습니다. '
      : '새 검사에서는 종류만 분류하고 합격과 불합격을 판정하지 않습니다. ') +
    '실시간 검사를 사용 중이면 변경 뒤 검사 상태를 확인하십시오.',
  splitNote: '학습·검증·시험에 쓸 사진을 자동으로 나눕니다.',
  next: '다음: 학습',
  trainingActive: '이번 학습에는 시작할 때 저장한 사진과 이름표를 사용합니다.',
  trainingRestricted: '학습 권한 필요',
  trainingRequest: '사진과 이름표를 정리한 뒤 담당자에게 학습을 요청하십시오.',
  selectedBar: '선택한 사진',
  chooseTarget: (n: number) => `사진 ${num(n)}장을 옮길 이름표`,
  allTargets: (n: number) => `이름표 ${num(n)}개 중 선택…`,
  organizeSelected: (n: number) => `선택한 ${num(n)}장 정리`,
  selectedCount: (n: number) => `${num(n)}장 선택`,
  /** 선택 막대: 사진을 옮기는 방법 */
  selectedHint: '옮길 이름표를 누르십시오.',
  moveTo: (name: string) => `→ ${name}`,
  remove: '삭제',
  removed: (n: number) => `사진 ${num(n)}장을 삭제했습니다.`,
  removeFailed: '사진을 삭제하지 못했습니다.',
  removeTitle: (n: number) => `선택한 사진 ${num(n)}장을 삭제하시겠습니까?`,
  removeBody: '사진 파일이 서버에서 영구적으로 삭제되며 복구할 수 없습니다.',
  removeConfirm: '영구 삭제',
  clearSelection: '선택 해제',
} as const;

export const checks = {
  repeatedLabel: (name: string) => `‘${name}’으로 보이는 이름표가 여러 개입니다.`,
  renameRepeated:
    '사진을 확인하고 한쪽 칸의 ‘이름 변경’을 누르십시오. 양품 이름표도 다시 확인하십시오.',
  duplicatesTitle: (n: number) => `중복 사진 ${kn(n)}쌍`,
  editorDuplicatesBody:
    '같은 사진이 학습과 시험에 섞이면 정확도가 실제보다 높게 나올 수 있습니다. 사진 화면의 ‘중복 확인’에서 남길 사진을 정하십시오.',
  duplicatesBody:
    '같은 사진이 학습과 시험에 섞이면 정확도가 실제보다 높게 나올 수 있습니다. 삭제 전에 프로젝트 전체의 중복 사진과 이름표를 확인합니다.',
  dedupe: '중복 사진 삭제',
  duplicatesConflict: (n: number) =>
    `이름표가 다르거나 한쪽만 이름표가 있는 ${kn(n)}쌍은 한꺼번에 삭제하지 않습니다. 남길 사진을 직접 정하십시오.`,
  duplicatesList: '중복 사진 목록',
  duplicateReview: '중복 사진 확인',
  duplicateScope:
    '프로젝트 전체에서 같은 사진을 찾았습니다. 한 쌍마다 먼저 넣은 사진과 나중에 넣은 사본을 차례로 표시합니다.',
  duplicateLoading: '프로젝트 전체의 중복 사진과 이름표를 확인하고 있습니다.',
  duplicateEmpty: '정리할 중복 사진이 없습니다.',
  duplicateLoadFailed: '중복 사진을 불러오지 못했습니다.',
  duplicateReload: '목록 다시 불러오기',
  duplicateMatched: '이름표가 같은 쌍만 정리합니다. 두 장 모두 이름표가 없는 쌍도 포함합니다.',
  duplicateProtected:
    '태그·맡긴 작업·위치 등 별도 정보가 있습니다. 사진 칸에서 확인한 뒤 정리하십시오.',
  duplicateView: (name: string) => `‘${name}’ 크게 보기`,
  duplicateSummary: (total: number, different: number) =>
    `전체 ${num(total)}쌍 · 이름표가 다른 사진 ${num(different)}쌍`,
  duplicateBatch: (n: number) => `사본 ${num(n)}장 삭제`,
  duplicateBatchLimit: (n: number) => `한 번에 앞에서부터 ${num(n)}장씩 삭제할 수 있습니다.`,
  duplicateBatchTitle: (n: number, filtered: boolean) =>
    `${filtered ? '검색 결과에서 ' : ''}사본 ${num(n)}장을 영구 삭제하시겠습니까?`,
  duplicateBatchBody:
    '같은 사진 중 먼저 넣은 한 장을 남기고, 이름표가 같은 사본만 삭제합니다. 삭제한 사진은 복구할 수 없습니다.',
  duplicateSingleTitle: (label: string) => `‘${label}’ 사진을 남기시겠습니까?`,
  duplicateSingleBody: (keep: string, label: string, drop: string, other: string) =>
    `‘${keep}’(${label}) 사진을 남깁니다. ‘${drop}’(${other}) 한 장은 영구 삭제되며 복구할 수 없습니다.`,
  duplicateFirst: '먼저 넣은 사진',
  duplicateCopy: '나중에 넣은 사본',
  duplicateRemoving: '선택한 사진과 원본을 대조한 뒤 삭제하고 있습니다.',
  duplicatesMore: (n: number) => `그 밖의 ${kn(n)}쌍은 ‘중복 사진 삭제’에서 확인할 수 있습니다.`,
  pairUnlabeled: '이름표 없음',
  keepIn: (label: string) => `${ro(label)} 정하기`,
  keepInAria: (label: string, drop: string) =>
    `'${label}'${particle(label, '이/가')} 맞습니다. '${drop}'에 있는 같은 사진은 삭제합니다`,
  keepDone: (label: string) =>
    `‘${label}’${particle(label, '을/를')} 남기고 같은 사진 한 장을 삭제했습니다.`,
  fewTitle: (name: string, n: number) => `'${name}' 사진 ${num(n)}장`,
  fewBody: (recommended: number, min: number, n: number) =>
    `이름표당 ${num(recommended)}장 이상을 권장합니다.${n < min ? ` ${num(min)}장 미만에서는 학습할 수 없습니다.` : ''}`,
  addMore: (name: string) => `'${name}' 사진 추가`,
  imbalanceTitle: '이름표별 사진 수 차이가 큽니다',
  imbalanceBody: (
    most: string,
    mostN: number,
    least: string,
    leastN: number,
    ratio: number,
    defectIsRare: boolean,
  ) =>
    `'${most}' ${num(mostN)}장, '${least}' ${num(leastN)}장으로 약 ${ratio}배 차이입니다. ` +
    (defectIsRare
      ? `이대로 학습하면 불량을 양품으로 판정하기 쉬운 모델이 됩니다. '${least}' 사진을 더 추가하는 것을 권장합니다.`
      : `이대로 학습하면 '${least}'${particle(least, '을/를')} 놓치기 쉬운 모델이 됩니다. '${least}' 사진을 더 추가하는 것을 권장합니다.`),
  unlabeledTitle: (n: number) => `이름표 없는 사진 ${num(n)}장`,
  noLabels: '이름표가 없는 사진은 학습에 사용되지 않습니다. 먼저 이름표를 만드십시오.',
  unlabeledBody: '이름표가 없는 사진은 학습에 사용되지 않습니다. 해당 이름표 칸으로 이동하십시오.',
  selectAll: '이름표 없는 사진 모두 선택',
  okTitle: '준비 완료',
  okBody: '사진 수와 이름표가 기준을 충족합니다.',
  boxesTitle: (cls: string, n: number) => `'${cls}' 박스 ${num(n)}개`,
  boxesBody: (recommended: number) => `종류당 ${num(recommended)}개 이상을 권장합니다.`,
  unseenTitle: (n: number) => `미확인 사진 ${num(n)}장`,
  unseenBody:
    '미확인 사진은 학습에 사용되지 않습니다. 사진을 열어 불량을 표시하거나 불량 없음으로 확인하십시오.',
  needTwoLabels: '이름표가 2개 이상 필요합니다.',
  needMorePhotos: (name: string, min: number, current: number) =>
    `'${name}' 사진이 ${num(current)}장입니다. 최소 ${num(min)}장이 필요하므로 ${num(min - current)}장 이상 추가하십시오.`,
  readyClassification: (photos: number, labels: number) =>
    `사진 ${num(photos)}장 · 이름표 ${num(labels)}개로 학습할 수 있습니다.`,
  readyDetection: (n: number) => `박스를 확인한 사진 ${num(n)}장으로 학습할 수 있습니다.`,
  needReviewed: (min: number, n: number) =>
    `사진을 ${num(min)}장 이상 확인하십시오 (현재 ${num(n)}장).`,
} as const;

export const detection = {
  conflict:
    '다른 편집자가 사진을 수정했습니다. 최신 박스를 불러왔습니다. 변경 내용을 확인해 주십시오.',
  refusedReload:
    '이번 변경은 저장되지 않았습니다. 최신 박스를 불러오지 못했습니다. 다시 불러오십시오.',
  reloadFailed:
    '최신 박스를 불러오지 못했습니다. 저장 여부를 확인하지 못했습니다. 다시 불러오십시오.',
  retryLoad: '다시 불러오기',
  saveError: '변경 내용을 저장하지 못했습니다.',
  saving: '저장 중입니다.',
  addClass: '불량 종류 추가',
  renameClass: '불량 종류 이름 바꾸기',
  deleteClass: '불량 종류 삭제',
  className: '불량 종류 이름',
  reservedName: '‘background’는 배경에 쓰는 이름입니다. 다른 불량 종류 이름을 입력하십시오.',
  saveClass: '저장',
  cancelClass: '취소',
  /** 빈 프로젝트: 학습에 쓸 사진을 처음 넣는다 (검사할 사진이 아니다) */
  empty: '사진을 여기에 끌어다 놓으십시오',
  pickPhotos: '사진 선택',
  addPhotos: '사진 더 넣기',
  labeledFolderNote:
    'COCO·YOLO 주석 폴더 가져오기는 제공하지 않습니다. 사진을 올린 뒤 이 화면에서 박스를 직접 그리십시오.',
  fewerBoxes: (cls: string, count: number) =>
    `${cls} 종류에서 확인한 박스가 ${num(count)}개입니다. 15개 이상을 권장합니다.`,
  ready: (count: number) => `확인한 사진 ${num(count)}장으로 학습할 수 있습니다.`,
  resize: '오른쪽 아래 모서리로 크기를 조절합니다.',
  evaluated: (split: string, total: number) =>
    `${split} 사진 ${num(total)}장의 불량 위치를 평가했습니다.`,
  counts: (cls: string, found: number, missed: number, falseCount: number) =>
    `'${cls}': 검출 ${num(found)}곳 · 놓침 ${num(missed)}곳 · 잘못 검출 ${num(falseCount)}곳`,
  mistakeCounts: (missed: number, falseCount: number) =>
    `놓침 ${num(missed)}곳 · 잘못 검출 ${num(falseCount)}곳`,
  selectedSplit: (split: string) =>
    `${split} 사진은 모델을 고르는 데도 사용했습니다. 처음 보는 사진에 대한 시험 성적은 아닙니다.`,
  heldOut: '학습 당시 따로 남겨 둔 시험 사진입니다.',
  located: (split: string, defects: number, found: number) =>
    `${split} 불량 사진 ${num(defects)}장 중 ${num(found)}장에서 실제 불량 위치를 찾았습니다`,
  locatedFact: (split: string, defects: number, found: number) =>
    `${split} 불량 사진 ${num(defects)}장 중 ${num(found)}장에서 실제 불량 위치를 찾았습니다.`,
  boxLimit: (split: string, n?: number) =>
    `${split} 사진${n ? ' ' + num(n) + '장' : ''}에서 박스 수가 한도를 넘어 평가를 마치지 못했습니다`,
  partial: (text: string) => `남은 박스만 집계 · ${text}`,
  noDefects: (split: string) => `${split} 사진에 표시된 불량이 없어 위치 성능을 확인할 수 없습니다`,
  passFromField: '현장 근거는 운영 모델을 지정한 뒤 쌓입니다. 비운영 검사는 제외합니다.',
  stale:
    '학습 후 사진이나 박스가 바뀌었습니다. 평가 당시 기록된 누락과 잘못 검출한 위치를 표시합니다.',
  legendTruth: '정답 (실선)',
  legendMissed: '놓친 정답 (파선)',
  legendFalse: '잘못 검출 (점선)',
  mistakes: '놓치거나 잘못 검출한 사진',
  unavailablePhoto: '이 사진을 불러올 수 없습니다.',
  judgmentCount: (count: number) =>
    count ? `불량 후보 ${num(count)}곳을 찾았습니다.` : '불량 후보를 찾지 못했습니다.',
  judgeUnverified: '불량이 없다고 판단할 근거가 부족합니다. 사진 전체를 확인하십시오.',
  judgmentPartial: (count: number) => `불량 후보 중 ${num(count)}곳만 표시합니다.`,
  judgeLimit: '박스 수가 표시 한도를 넘었습니다. 사진 전체를 확인하십시오.',
  judgeCheck: '사람이 사진 전체를 확인해야 합니다.',
  judgmentBox: (cls: string, confidence: number | null) =>
    `${cls} · 확신도 ${confidence === null ? '없음' : scorePercentText(confidence)}`,
  candidateSelection:
    '후보를 누르면 해당 박스가 파란 실선으로, 나머지는 빨간 파선으로 표시됩니다. 다시 누르면 강조가 해제됩니다.',
  candidateList: '검출한 불량 후보와 확신도',
  showCandidates: '검출한 후보 표시',

  boxDeleted: '박스를 삭제했습니다.',
  photoList: '사진 목록',
  reviewedAria: ', 확인됨',
  stageAria: (file: string) => `${file}. 마우스로 드래그하여 박스를 지정합니다`,
  boxAria: (cls: string, selected: boolean) =>
    `${cls} 박스${selected ? ', 선택됨. 화살표 키로 이동' : ''}`,
  prev: '← 이전 사진',
  next: '다음 사진 →',
  classLabel: '불량 종류',
  classPick: '지정할 불량 종류',
  help: "사진 위에서 드래그하여 박스를 지정합니다. 박스를 끌어 옮기고 오른쪽 아래 모서리로 크기를 조절합니다. 키보드: '박스 추가' 후 화살표로 이동, Shift+화살표로 크기 조절, Delete로 삭제합니다.",
  addBox: '+ 박스 추가',
  none: '불량 없음',
  boxesOfPhoto: (n: number) => `이 사진의 박스 ${num(n)}개`,
  deleteBoxAria: (i: number) => `${i}번 박스 삭제`,
  delete: '삭제',
  noBoxes: '박스 없음',
  reviewedCount: (done: number, total: number) => `확인한 사진 ${num(done)} / ${num(total)}`,
} as const;

export const train = {
  stages: ['사진 정리', '서버 장치 준비', '모델 학습', '검증'],
  stageSplit: (train: number, val: number, test: number, anomaly: boolean) =>
    `사진 ${num(train + val + test)}장 중 ${anomaly ? '학습용 양품' : '학습'} ${num(train)}장, ${anomaly ? '기준 설정' : '검증'} ${num(val)}장, 시험 ${num(test)}장`,
  validationOnly: (n: number) => `검증 사진 ${num(n)}장으로 확인합니다.`,
  validationDone: '검증을 마쳤습니다.',
  checkingValidation: '검증 결과를 확인하고 있습니다.',
  candidateValidation: (n: number) =>
    `검증 사진 ${num(n)}장으로 확인합니다. 시험 사진은 후보 선택에 쓰지 않습니다.`,
  stagePhotos: (n: number, train: number, validation: number) =>
    `사진 ${num(n)}장 중 학습 ${num(train)}장, 검증·시험 ${num(validation)}장`,
  stageTraining: (round: number, total: number) =>
    total > 0 ? `${num(round)} / ${num(total)}회차 진행 중` : `${num(round)}회차 진행 중`,
  stageTrainingDone: (total: number) => (total > 0 ? `${num(total)}회차 완료` : '완료'),
  stageValidation: (n: number) => `검증·시험 사진 ${num(n)}장으로 정확도를 측정합니다.`,
  progressLabel: '학습 진행',
  loadFailed: '프로젝트를 불러오지 못했습니다.',
  toastStopped: '학습을 중지했습니다.',
  toastStopping: '중지 요청을 전달했습니다. 서버가 중지를 확인하면 알려 드립니다.',
  stopFailed: '중지하지 못했습니다.',
  doneToast: '모델 학습이 완료되었습니다. 결과를 확인하십시오.',
  /** 시작 단추 위의 세 줄: 사진, 부족한 것, 걸리는 시간 */
  facts: {
    photos: '사진',
    missing: '부족한 것',
    time: '예상 시간',
    checking: '확인하는 중',
    nothing: '없음',
    blocked: '시작할 수 없습니다. 까닭은 아래에 있습니다.',
    of: (name: string, n: number) => `${name} ${num(n)}장`,
    added: (n: number) => `새로 추가한 사진 ${num(n)}장`,
    few: (label: string, n: number, enough: number) =>
      `‘${label}’ 사진 ${num(n)}장(${num(enough)}장 이상 권장)`,
    testDefects: (n: number, minimum: number) => `시험 불량 ${num(n)}장(${num(minimum)}장 필요)`,
    noDefects: '불량 사진 0장',
    noPretrained: '사전 학습 파일',
    candidates: (n: number) => `후보 ${num(n)}개 전체`,
    notices: (n: number) => `안내 ${num(n)}건`,
  },
  checkingPlan: '현재 사진 수와 학습 조건을 확인하고 있습니다.',
  recheckPlan: '학습 조건 다시 확인',
  pendingLabels: (n: number) => `두 사람 확인이 끝나지 않은 사진 ${num(n)}장`,
  pendingLabelDetail: (below: number) =>
    (below ? `이 중 ${num(below)}장은 일치 기준에 미달합니다. ` : '') +
    '반려하기 전까지는 첫 번째 표시가 학습 자료에 남습니다. 학습 전에 두 번째 확인자가 오늘에서 동의나 반려를 마치도록 요청하십시오.',
  refreshLabels: '확인 상태 다시 읽기',
  planFailed: '사진 수와 학습 조건을 확인하지 못했습니다. 다시 시도한 뒤 학습을 시작하십시오.',
  recapClasses: (isLocation: boolean) => (isLocation ? '불량 종류' : '이름표'),
  recapCount: (n: number) => `${num(n)}개`,
  firstEstimate: '이 조건으로 학습한 기록이 없습니다',
  estimateRange: ({ shortest, longest }: { shortest: number; longest: number }) => {
    const time = (seconds: number) => {
      const s = Math.max(1, Math.round(seconds));
      return s < 60 ? `${s}초` : `${num(Math.floor(s / 60))}분` + (s % 60 ? ` ${s % 60}초` : '');
    };
    return time(shortest) === time(longest) ? time(shortest) : `${time(shortest)}~${time(longest)}`;
  },
  recapEstimateValue: (seconds: number) => `약 ${durationText(seconds)}`,
  estimateBasis: (runs: number) =>
    runs === 1
      ? '이 서버에서 같은 조건(사진 수·사진 크기·속도·장치)으로 끝난 학습 1번의 기록입니다. 실제 시간은 달라질 수 있습니다.'
      : `이 서버에서 같은 조건(사진 수·사진 크기·속도·장치)으로 끝난 학습 ${num(runs)}번의 최단·최장 시간입니다.`,
  estimateAllBasis:
    '이 서버에서 후보마다 같은 조건(사진 수·사진 크기·속도·장치)으로 끝난 학습의 최단·최장 시간을 각각 더했습니다. 대기 시간은 넣지 않았고 실제 시간은 달라질 수 있습니다.',
  titleDone: '학습 완료',
  titleStopping: '학습을 중지하는 중',
  titleRunning: '모델 학습 중',
  titleWaiting: '학습 대기 중',
  reservationLead: '서버에서 이전 작업이 끝났는지 확인해야 학습을 시작할 수 있습니다.',
  statusUnknown: '학습 상태를 확인할 수 없습니다',
  statusRetry: '서버에 학습 상태를 다시 확인하고 있습니다.',
  queueClock: '장치가 배정되면 남은 시간을 계산합니다.',
  leadDone: '학습한 모델의 평가 결과를 엽니다.',
  leadRunning: '학습이 끝나면 이 화면에서 결과를 열 수 있습니다.',
  elapsed: '경과 시간',
  movingToResult: '· 결과 화면으로 이동 중…',
  stoppingNote: '중지를 접수했습니다. 서버가 학습 종료와 장치 반납을 확인하는 중입니다.',
  stopButton: '학습 중지',
  stoppingButton: '중지하는 중…',
  confirmTitle: '학습을 중지하시겠습니까?',
  confirmBody: '진행 중인 학습 결과는 저장되지 않습니다. 사진과 이름표는 유지됩니다.',
  confirmKeep: '학습 계속',
  confirmStop: '중지',
  failedTitle: '학습에 실패했습니다',
  failedFallback: '서버에서 학습 중 오류가 발생했습니다.',
  retrain: '다시 학습',
  retrainPlan: (speed: string, maxRuns: number) =>
    `다시 학습 · ${speed} — ${maxRuns === 1 ? '기본 모델 1개를 학습합니다.' : `후보를 최대 ${maxRuns}개 학습해 검증 결과로 고릅니다.`} 이전 고급 학습 조건을 자동으로 불러오지 않습니다.`,
  /** 다른 후보만 처음부터 시작하게 되는 서버: 어느 강도에서도 기본 모델 하나다 */
  onlyDefault: {
    again:
      '다시 학습 · 기본 모델 1개를 학습합니다. 이전 고급 학습 조건을 자동으로 불러오지 않습니다.',
  },
  checkSearch: '후보 시험 설정 확인',
  checkAdvanced: '고급 학습 설정 확인',
  newTraining: (speed: string) => `새 학습 시작 (${speed})`,
  backToData: '사진과 이름표로 돌아가기',
  stoppedTitle: '학습을 중지했습니다',
  stoppedLead:
    '서버가 학습 종료와 장치 반납을 확인했습니다. 사진과 이름표는 유지되며 언제든 다시 시작할 수 있습니다.',
  builtTitle: '학습된 모델이 있습니다',
  readyTitle: '학습 시작',
  differentModel: '새 모델의 평가를 확인하십시오. 운영 모델은 지정할 때까지 바뀌지 않습니다.',
  activeResult: '운영 모델 결과 보기',
  start: '학습 시작',
  starting: '시작하는 중…',
  blockedTitle: '아직 학습할 수 없습니다',
  viewResult: '결과 보기',
  longRun:
    '학습에는 수 분 이상 걸릴 수 있습니다. 이 화면을 닫아도 서버에서 학습은 계속 진행됩니다.',
  startFailedTitle: '학습을 시작하지 못했습니다',
  startFailed: '학습을 시작하지 못했습니다. 잠시 후 다시 시도하십시오.',
  advancedSummary: '학습 방식과 안내',
  firstSplit: '학습·검증·시험 비율 정하기',
  firstSplitHint:
    '학습·검증·시험 비율은 첫 학습 전에만 정할 수 있습니다. 확인한 사진이 30장 이상이면 시험 사진도 따로 둡니다.',
  precision: '학습 강도',
  precisionHint:
    '빠르게는 기본 모델 1개를 학습합니다. 보통은 최대 2개, 꼼꼼하게는 최대 4개를 실사 검증 사진으로 비교합니다.',
  serverDecides: '사진 크기와 사용할 장치는 서버가 자동으로 지정합니다.',
  imageSize: '사진 크기',
  imageSizeOptions: ['자동 (권장: 640)', '320 — 빠름', '1024 — 작은 불량용'],
  device: '사용할 장치',
  deviceOptions: ['자동 (GPU 1 · 사용 가능)', 'GPU 2 · 다른 사용자가 사용 중', 'CPU — 느림'],
  moreSettings: '세부 설정을 직접 정하려면 아래에서 ‘고급’을 누르십시오.',
  firstSettings: '첫 모델을 만든 뒤에는 ‘고급’에서 세부 설정을 직접 정할 수 있습니다.',
  speeds: { fast: '빠르게', normal: '보통', precise: '꼼꼼하게' },
} as const;

const unreadResults = {
  training: '학습할 때의 평가',
  reevaluation: '현재 기준으로 다시 평가한 결과',
  comparison: '모델을 비교한 결과',
} as const;

export const result = {
  temperatureAtBound: '모델마다 점수 기준이 다릅니다. 같은 사진에서 두 모델의 판정을 비교하십시오.',
  filesUnreadable,
  /** 결과의 제목 앞: 아래의 수는 읽은 사진만 센 것이다 */
  readableOnly: '읽을 수 있는 사진 기준 · ',
  /** 모델 목록의 펼친 행. 결과 화면은 아래의 긴 문장을 쓴다 */
  unreadRow: (parts: readonly (keyof typeof unreadResults)[]) =>
    `${parts.map((part) => unreadResults[part]).join(', ')}가 있으나 읽을 수 없는 부분이 있어 놓친 불량이 몇 장인지 알 수 없습니다.`,
  unreadResults: (parts: readonly (keyof typeof unreadResults)[]) =>
    `${parts.map((part) => unreadResults[part]).join(', ')}에 읽을 수 없는 부분이 있어 놓친 불량이 몇 장인지 알 수 없습니다. 아래의 목록과 수치에는 읽을 수 있는 사진만 있어 완전하지 않습니다. 서버 관리자에게 이 모델의 저장된 평가를 확인하도록 요청하십시오.`,
  inputHold: {
    tag: '사용 중지',
    title: '학습·평가 사진의 형식 문제로 모델 사용을 중지했습니다',
    reason:
      '이전 버전에서 일부 사진의 밝기나 장수를 잘못 읽었습니다. 이 모델의 평가 수치로 검사 기준을 정하지 마십시오.',
    remedy: '사진 형식을 바로잡고 모델을 처음부터 다시 학습하십시오.',
    restricted: '기존 검사 기록을 확인하고 품질 담당자에게 사진 형식 확인과 재학습을 요청하십시오.',
    data: '사진 형식 확인',
    list: '학습 모델 목록',
    history: '이전 평가 기록',
    scope: (split: string | null | undefined, total: number) =>
      `${split === 'test' ? '시험' : split === 'val' ? '검증' : '평가'} 사진 ${total.toLocaleString('ko-KR')}장`,
    missed: (defects: number, missed: number) =>
      `불량 사진 ${defects.toLocaleString('ko-KR')}장 중 ${missed.toLocaleString('ko-KR')}장 놓침`,
    location: (n: number) => `불량 위치를 찾지 못한 사진 ${n.toLocaleString('ko-KR')}장`,
    note: '아래 수치는 학습 당시에 저장한 기록입니다. 검사 성능을 보장하지 않습니다.',
    noCounts: '이전 평가에서 놓친 불량 수를 확인할 수 없습니다.',
  },
  deletedModel: {
    title: '최근 학습한 모델을 삭제했습니다',
    lead: '삭제 전의 평가 요약을 볼 수 있습니다. 새 사진을 검사하려면 모델을 다시 학습하십시오.',
    restricted:
      '삭제 전의 평가 요약을 볼 수 있습니다. 새 사진을 검사하려면 품질 담당자에게 재학습을 요청하십시오.',
    history: '삭제한 모델의 평가 요약',
    hide: '평가 요약 접기',
    when: (at: string) => (at ? `${at}에 삭제` : '삭제 시각 미확인'),
    matched: (correct: number) => `정답 ${num(correct)}장`,
    noDefects: '이 평가에는 불량 사진이 없어 놓친 불량 수를 확인할 수 없습니다.',
    caution: '삭제 전에 저장한 평가 기록입니다. 현재 검사나 출하 판정의 근거로 쓰지 마십시오.',
    failed: '삭제한 모델의 평가 요약을 불러오지 못했습니다.',
    retry: '다시 시도',
  },
  beforeTraining: {
    title: '학습을 마친 모델이 없습니다',
    prepare:
      '사진과 이름표를 준비한 뒤 ‘다음: 학습’을 누르십시오. 학습이 끝나면 여기에서 결과를 확인할 수 있습니다.',
    restricted: '담당자가 학습을 마치면 여기에서 결과를 확인할 수 있습니다.',
    running: '학습 중입니다. 학습이 끝나면 여기에서 결과를 확인할 수 있습니다.',
    returnToTraining: '학습 화면에서 최근 작업의 상태를 확인하고 학습을 마치십시오.',
    goToData: '사진과 이름표로 이동',
    goToProgress: '학습 진행 확인',
    goToTraining: '학습으로 이동',
  },
  loadFailed: '결과를 불러오지 못했습니다.',
  checking:
    '결과를 확인하고 있습니다. 평가 사진이 학습 당시의 사진과 같은지 비교한 뒤 평가합니다. 사진이 많으면 몇 분이 걸리며, 화면을 닫아도 확인은 계속됩니다.',
  modelChanged:
    '결과를 읽는 동안 모델이 바뀌었습니다. 다시 시도하여 현재 모델의 결과를 확인하십시오.',
  judgeChanged: '모델이나 판정 기준이 바뀌었습니다. 현재 결과를 확인하고 사진을 다시 선택하십시오.',
  reloadCurrent: '현재 결과 불러오기',
  loading: '결과를 불러오는 중…',
  backToResult: '결과로 돌아가기',
  justDone: '학습 완료',
  tallyCaption: (split?: 'val' | 'test') =>
    `${split === 'test' ? '시험' : split === 'val' ? '검증' : '평가'} 사진 정답`,
  /** 결과의 큰 숫자: 놓친 불량, 그다음 과검출. 전체 정답 비율은 그 아래의 보조 수치다 */
  outcome: {
    missed: (word: string, defects: number, missed: number) =>
      `${word} 불량 ${num(defects)}장 중 ${num(missed)}장 놓침`,
    overcalls: (goods: number, over: number) => `양품 ${num(goods)}장 중 ${num(over)}장 과검출`,
    noDefects: (word: string) => `${word} 사진에 불량이 없어 놓친 불량을 확인하지 못했습니다`,
    unmeasured: '미측정',
    /** 큰 숫자 앞의 말: 찾은 수와 놓친 수를 같은 모양으로 두지 않는다 */
    lost: '놓침',
    wrong: '오분류',
    right: '정답',
    missedTerm: '놓친 불량',
    overcallTerm: '과검출',
    missedCaption: '놓친 불량 / 불량 사진',
    overcallCaption: '과검출 / 양품 사진',
    noDefectCaption: '놓친 불량 · 평가한 불량 사진 없음',
    correct: (correct: number, total: number) => `정답 ${num(correct)} / ${num(total)}`,
    accuracy: (text: string) => `정확도 ${text}`,
  },
  confusionCaption: '행: 정답, 열: 모델 판정',
  confusionCorner: '정답 \\ 판정',
  wrongTitle: '오판정 사진',
  openWrong: '사진 열기',
  missedBasis: (split: string, line: string) =>
    `${split === 'test' ? '시험' : '검증'} 불량 · 합격 후보를 재검으로 보내기 전의 판정 · ${line}`,
  wrongLead: '정답과 모델 판정을 한 문장으로 표시합니다. 사진을 누르면 크게 볼 수 있습니다.',
  noWrong: '평가한 사진을 모두 맞혔습니다.',
  noWrongOriginal: (scope: string) =>
    `${scope} 기준으로 오판정한 사진이 없습니다. 현재 조건의 평가 상태는 화면 위에서 확인하십시오.`,
  wrongPartial: (shown: number) =>
    shown
      ? '저장된 평가의 일부를 읽을 수 없어 목록이 완전하지 않습니다. 오판정한 사진이 더 있을 수 있습니다.'
      : '저장된 평가의 일부를 읽을 수 없어 오판정한 사진을 모두 확인할 수 없습니다. 오판정이 없다는 뜻이 아닙니다.',
  groupTitle: {
    missed: '불량을 양품으로 오분류',
    falseAlarm: '양품을 불량으로 오분류',
    other: '오판정',
  },
  groupBody: {
    missed:
      '이 중 판정 기준 이상으로 합격 후보가 된 사진만 놓친 불량입니다. 재검으로 보낸 오분류도 확인하십시오.',
    falseAlarm: '양품을 버리거나 다시 검사하게 되는 오류입니다.',
    other: '',
  },
  setNormalForOrder: '양품 이름표를 지정하면 불량을 양품으로 오분류한 사진을 먼저 보여 드립니다.',
  setNormalLink: '사진과 이름표에서 지정',
  wrongShown: (shown: number, total: number) => `${num(total)}장 중 ${num(shown)}장 표시`,
  wrongShowAll: (n: number) => `모두 보기 (${num(n)}장)`,
  detailSummary: '상세 수치',
  tester: '단일 사진 판정',
  testerDrop: '사진을 여기에 끌어다 놓으십시오',
  testerNote: '즉시 판정합니다. 이 사진은 학습에 사용되지 않습니다.',
  noRecord: '이 판정은 검사 기록에 남지 않습니다.',
  noReview: '이 판정은 검사 기록과 확인 대기 목록에 남지 않습니다.',
  recordInFolder: '기록을 남기려면 폴더 검사를 시작하십시오.',
  singleOnly: '단일 사진 판정 · 검사 기록 없음',
  testerPick: '사진 선택',
  orSample: '또는 예시 사진:',
  sampleAria: (i: number) => `예시 사진 ${i}로 판정`,
  judging: '판정 중…',
  judgeFailed: '판정하지 못했습니다. 다시 시도하십시오.',
  judgedPhoto: '판정한 사진',
  seconds: (s: number, roundTrip = false) =>
    `${roundTrip ? '전송 포함 응답 시간' : '판정 시간'} ${s < 0.1 ? '0.1초 미만' : `${s}초`}`,
  wrongAria: (i: number) => `오판정 사진 ${i}`,
  suspect: '이름표 의심',
  truth: '정답',
  model: '모델',
  confidenceTail: (pct: number) => `(확신도 ${pct}%)`,
} as const;

/** 판정 한 단어 (서버의 OK/NG/REVIEW) */
export const verdictWord = { OK: '합격', NG: '불합격', REVIEW: '재검' } as const;

export { confidenceWord } from './messages.format';

export const server = {
  /** 서버가 이름으로 주는 건너뜀 이유 */
  skipReason: {
    hidden: '숨김 파일입니다',
    not_image: '사진이 아닙니다',
    too_large: '50 MiB를 초과합니다',
    unreadable: '사진이 손상되었거나 읽을 수 없는 형식입니다',
    unsupported_format: `${photoFormats} 형식이 아닙니다`,
    unsupported_depth: '장비의 밝기 범위에 맞춰 8비트로 변환하십시오',
    multiple_frames: '사진이 여러 장 있습니다. 한 장씩 나누어 저장하십시오',
    unpaired_json: '같은 폴더에 같은 이름의 사진이 없는 JSON입니다',
    other: '제외되었습니다',
  } as Record<string, string>,
  skipLine: (name: string, reason: string) => `\`${name}\`: ${reason}.`,
  monthDay: (m: number, d: number) => `${m}월 ${d}일`,
  madeOn: (day: string) => ` · ${day} 생성`,
  status: {
    training: (made: string) => `모델 학습 중${made}`,
    trainingBadge: '학습 중',
    trained: (made: string) => `모델 완성${made}`,
    trainedBadge: '결과 보기',
    deletedModel: (made: string) => `최근 학습 모델 삭제됨${made}`,
    cancelled: (made: string) => `학습 중지됨${made}`,
    resumeBadge: '이어서 진행',
    arranging: (n: number, made: string) => `사진 ${num(n)}장 정리 중${made}`,
    noPhotos: (made: string) => `사진 추가 필요${made}`,
    noPhotosReadOnly: (made: string) => `아직 사진 없음${made}`,
  },
  deviceChosen: (device: string) =>
    /^cuda:\d+$/.test(device)
      ? `서버 지정 장치: GPU (작업 내 번호 ${device.slice(5)})`
      : `서버 지정 장치: ${device}`,
  deviceByServer: '장치는 서버가 지정합니다.',
  /** 서버가 대기 이유를 주지 않았을 때 (새 서버의 첫 학습도 잠깐 이 상태를 거친다): 다른 작업이 있다고 단정하지 않는다 */
  deviceQueued: '학습 준비로 대기 중입니다. 장치가 배정되면 바로 시작합니다.',
  waitReasons: {
    uncertain_reservation:
      '이전 학습의 종료를 확인하지 못해 장치 예약을 유지하니 관리자에게 장치 사용 여부를 문의하십시오. 서버 관리자는 관리 → GPU에서 예약을 확인하십시오.',
    device_reserved: '장치 배정을 기다리고 있습니다. 앞선 작업이 장치를 사용 중일 수 있습니다.',
    priority: '배정 순서를 기다리고 있습니다. 서버가 우선순위와 장치 사용 현황을 확인합니다.',
    no_free_gpu:
      '지금 사용할 수 있는 GPU가 없어 대기 중입니다. 다른 작업의 장치 사용이 끝나면 시작합니다.',
    insufficient_gpu_memory:
      '쓸 수 있는 GPU의 남은 메모리가 이 학습에 모자라 대기 중입니다. 다른 작업이 메모리를 풀면 시작합니다.',
    gpu_concurrency_limit:
      '관리자가 정한 동시 학습 수에 이르러 대기 중입니다. 진행 중인 학습이 끝나면 시작합니다.',
    gpu_inventory_unavailable:
      '서버가 GPU 상태를 읽지 못해 대기 중입니다. 관리자에게 알려 주십시오.',
  } as Record<string, string>,
  deviceStopping: '중지를 요청했습니다. 서버가 중지를 확인하는 중입니다.',
  splitWord: (split: 'val' | 'test') => (split === 'test' ? '시험' : '검증'),
  confusionAll: (name: string, n: number) => `'${name}' 사진 ${num(n)}장 모두 정답`,
  confusionSome: (name: string, n: number, hit: number, wrong: string) =>
    `'${name}' 사진 ${num(n)}장 중 ${num(hit)}장 정답. ${wrong} 오판정`,
  confusionWrong: (v: number, name: string) =>
    `${num(v)}장은 '${name}'${particle(name, '으로/로')}`,
  staleAdvice:
    '학습 뒤 사진이나 이름표가 바뀌었습니다. 아래 숫자와 오판정 사진은 학습할 때 고정한 자료 기준이며, 바뀐 것은 다음 학습부터 반영됩니다.',
  usedForSelection: (word: string) =>
    `이 ${word} 사진은 모델 선택에도 사용되었습니다. 따라서 이 수치는 처음 보는 사진에 대한 시험 성적이 아닙니다.`,
  heldOut: '학습 중 모델 선택에 사용하지 않은 시험 사진으로 확인한 결과입니다.',
  fewSamples: (n: number) => `평가 사진이 ${num(n)}장뿐이어서 수치가 크게 변동할 수 있습니다.`,
  nextWithWrong:
    "오판정 사진의 이름표가 맞는지 확인하고, 현장 사진으로 '단일 사진 판정'도 수행하십시오.",
  nextNoWrong: "현장 사진으로 '단일 사진 판정'을 수행하십시오.",
  relabelAction: (prediction: string) =>
    `이름표를 '${prediction}'${particle(prediction, '으로/로')} 변경`,
  currentCorrection: (label: string | null) =>
    label == null ? '현재 이름표 없음' : `현재 이름표 ‘${label}’`,
  removedInput: '학습 후 사진이 제외되거나 삭제되어 이름표를 바꿀 수 없습니다.',
  unavailablePrediction:
    '모델이 예측한 이름표가 현재 목록에 없습니다. 사진과 이름표에서 확인하십시오.',
  resolvedRelabel: (prediction: string) =>
    `'${prediction}'${particle(prediction, '으로/로')} 이동 · 다음 학습에 반영`,
  factSimple: (word: string, total: number, correct: number) =>
    `${word} 사진 ${num(total)}장 중 ${num(correct)}장 정답`,
  noEvaluation: '평가할 사진이 없습니다',
  headline: (word: string, total: number, correct: number) =>
    `${word} 사진 ${num(total)}장 중 ${num(correct)}장 정답`,
  metricAccuracyTerm: '정확도',
  metricAccuracy: (word: string) => `${word} 사진 중 정답 비율`,
  metricCorrectTerm: '정답 수',
  metricCorrectDesc: '정답 사진 / 평가 사진',
  metricSelectionValue: { yes: '예', no: '아니요' },
  metricSelectionDesc: '모델 선택에도 사용된 사진인지 여부',
  metricSelectionTerm: '모델 선택에 사용',
  noConfusion: '이 결과에는 정답·판정별 표가 없습니다.',
  judgeBase: (prediction: string, confidence: number | null) =>
    `모델 판정: '${prediction}'.${confidence === null ? '' : ` 확신도 ${confidence}%.`}`,
  judgeVerdictOk: '합격',
  judgeVerdictBad: '불합격',
  judgeVerdictReview: '재검',
  judgeHeld: '자동 합격이 보류되어 재검으로 판정했습니다. 작업자가 다시 확인하십시오.',
  judgeReview: '확신도가 기준 미만이므로 재검으로 판정했습니다. 작업자가 다시 확인하십시오.',
  judgeNormal: (prediction: string, ok: boolean, verdict: string) =>
    `'${prediction}'${particle(prediction, '은/는')} 양품 이름표${ok ? '이므로' : '가 아니므로'} '${verdict}'으로 판정했습니다.`,
  blankPhotoName: '대표 사진',
  coverFile: '대표 사진',
  errors: {
    modelNotReady: '학습된 모델이 없습니다. 먼저 학습을 진행하십시오.',
    noFiles: '가져올 폴더나 사진을 먼저 선택하십시오.',
    importEmpty: `${photoFormats} 형식의 사진이 있는 폴더를 선택하십시오.`,
    importNone: '사진을 한 장도 가져오지 못했습니다.',
    importAllFailed: (n: number) => `선택한 사진 ${num(n)}장을 모두 가져오지 못했습니다.`,
    movePartial: (moved: number, total: number, why: string) =>
      `${num(total)}장 중 ${num(moved)}장을 이동한 후 중단되었습니다. ${why}`,
    unsupportedSpeed: (speed: string) =>
      `'${speed}'${particle(speed, '은/는')} 아직 선택할 수 없습니다.`,
    projectBusy:
      '이 변경은 학습이나 가져오기가 끝난 뒤에 할 수 있습니다. 사진과 이름표 편집은 학습 중에도 됩니다.',
    judgeNoFile: '판정할 사진을 끌어다 놓으십시오.',
  },
  soonNames: {
    location: '불량 위치 검출',
    sample: '샘플 프로젝트',
    save: '박스 저장',
    thisAction: '이 처리',
  },
} as const;

// 로그인 전이나 다음 계정의 화면에는 앞사람이 그린 내용의 종류를 알리지 않는다.
function unsavedTopic(word: string): string {
  const kinds = accounts.unsavedKinds;
  const drawing = word === kinds.annotation || word === kinds.mask;
  return josa(drawing ? kinds.other : word, '은/는');
}

export const accounts = {
  login: '로그인',
  logout: '로그아웃',
  logoutEverywhere: '모든 기기에서 로그아웃',
  logoutEverywhereNote: '다른 브라우저와 기기의 로그인도 함께 끝납니다.',
  username: '로그인 아이디',
  displayName: '표시 이름',
  displayNameInvalid: '표시 이름은 제어 문자 없이 1~80자로 입력하십시오.',
  saveDisplayName: '이름 저장',
  lastAdministrator: '마지막 관리자의 사용을 중지할 수 없습니다.',
  unknownUser: '그 사용자를 찾을 수 없습니다. 목록을 새로 고친 뒤 다시 확인하십시오.',
  password: '비밀번호',
  users: '사용자 관리',
  add: '사용자 추가',
  reset: '비밀번호 재설정',
  disable: '사용 중지',
  enable: '사용 재개',
  error: '요청을 처리할 수 없습니다. 입력 내용과 접속 상태를 확인하십시오.',
  invalid:
    '로그인 아이디와 비밀번호를 확인하십시오. 여러 번 잘못 입력했다면 15분 뒤에 다시 시도하거나 관리자에게 비밀번호 재설정을 요청하십시오.',
  loginBusy: '로그인 요청이 많습니다. 잠시 뒤 다시 시도하십시오.',
  usernameRequired: '로그인 아이디를 입력하십시오.',
  passwordRequired: '비밀번호를 입력하십시오.',
  displayNameRequired: '표시 이름을 입력하십시오.',
  diskFull: '서버 저장 공간이 부족해 로그인할 수 없습니다. 관리자에게 공간 확보를 요청하십시오.',
  changeSpace:
    '서버 저장 공간이 부족해 계정 변경 결과를 확인할 수 없습니다. 여유 공간을 확보한 뒤 계정 상태를 확인하십시오. 서버 파일에 접근할 수 없으면 관리자에게 공간 확보를 요청하십시오.',
  loading: '접속 상태를 확인하는 중…',
  loginLead:
    '이 서버에 등록한 아이디와 비밀번호를 입력하십시오. 계정이 없으면 관리자에게 요청하십시오.',
  passwordHelp:
    '비밀번호는 12자 이상 1,024자 이하입니다. 같은 글자의 반복, 1234·abcd·qwerty 같은 연속, 로그인 아이디, 흔한 비밀번호는 쓸 수 없습니다. 여기서 정한 비밀번호는 임시 비밀번호이며 사용자가 처음 로그인할 때 새 비밀번호로 바꿉니다.',
  ownPasswordHelp:
    '12자 이상 1,024자 이하로 정하십시오. 같은 글자의 반복, 1234·abcd·qwerty 같은 연속, 로그인 아이디, 흔한 비밀번호는 쓸 수 없습니다. 서로 관계없는 단어 몇 개를 띄어 쓰면 기억하기 쉽고 추측하기 어렵습니다.',
  weak: {
    too_short: '비밀번호는 12자 이상이어야 합니다. 글자를 더 넣으십시오.',
    too_long: '비밀번호는 1,024자 이하로 정하십시오.',
    repeated:
      '같은 글자나 짧은 묶음을 되풀이한 비밀번호는 쓸 수 없습니다. 서로 다른 글자를 섞으십시오.',
    sequential:
      '1234·abcd·qwerty처럼 차례대로 이어지거나 자판 순서를 따른 비밀번호는 쓸 수 없습니다.',
    contains_username:
      '로그인 아이디가 들어간 비밀번호는 쓸 수 없습니다. 아이디와 관계없는 비밀번호를 정하십시오.',
    common:
      '흔히 쓰이는 비밀번호이거나 흔한 단어에 숫자·기호만 덧붙인 비밀번호입니다. 추측하기 어려운 단어를 조합하십시오.',
  },
  weakOther: '이 비밀번호는 쓸 수 없습니다. 다른 비밀번호를 정하십시오.',
  currentWrong: '현재 비밀번호가 맞지 않습니다. 다시 입력하십시오.',
  samePassword: '새 비밀번호는 현재 비밀번호와 달라야 합니다.',
  confirmMismatch: '새 비밀번호와 확인 입력이 다릅니다. 같은 비밀번호를 두 번 입력하십시오.',
  tooManyAttempts:
    '비밀번호를 여러 번 잘못 입력했습니다. 15분 뒤에 다시 시도하거나 관리자에게 재설정을 요청하십시오.',
  changePassword: '비밀번호 변경',
  changePasswordLead:
    '현재 비밀번호를 확인한 뒤 새 비밀번호로 바꿉니다. 바꾸면 이 브라우저를 제외한 다른 기기의 로그인은 끝납니다.',
  currentPassword: '현재 비밀번호',
  confirmPassword: '새 비밀번호 확인',
  passwordChanged: '비밀번호를 바꾸었습니다. 다른 기기의 로그인은 끝났습니다.',
  temporaryTitle: '새 비밀번호 정하기',
  /** 관리자가 정한 임시 비밀번호, 또는 지금의 기준에 맞지 않는 이전 비밀번호로 로그인했을 때 */
  temporaryLead:
    '관리자가 정한 임시 비밀번호이거나 지금의 비밀번호 기준에 맞지 않는 비밀번호로 로그인했습니다. 방금 입력한 비밀번호를 임시 비밀번호 칸에 넣고, 본인만 아는 새 비밀번호로 바꾸십시오.',
  temporaryCurrent: '임시 비밀번호',
  savePassword: '비밀번호 바꾸기',
  stateTemporary: '임시 비밀번호\n(첫 로그인 때 변경)',
  doneTemporary:
    '임시 비밀번호로 재설정했습니다. 기존 로그인을 종료하고 로그인 실패 횟수를 초기화했습니다. 다음 로그인 때 변경해야 합니다.',
  resumed: '계정 사용을 재개했습니다. 로그인 실패 횟수를 초기화했습니다.',
  ended: {
    idle: '오랫동안 사용하지 않아 로그인이 끝났습니다. 다시 로그인하면 보던 화면으로 돌아갑니다.',
    absolute: (hours: number) =>
      `로그인한 지 ${hours}시간이 지나 로그인이 끝났습니다. 다시 로그인하면 보던 화면으로 돌아갑니다.`,
    ended:
      '로그아웃했거나 비밀번호 변경·관리자 조치로 로그인이 끝났습니다. 다시 로그인하면 보던 화면으로 돌아갑니다.',
    missing: '로그인이 끝났습니다. 다시 로그인하면 보던 화면으로 돌아갑니다.',
  },
  unsaved: (label: string, time: string) =>
    `로그인이 끝나 ${unsavedTopic(label)} 저장되지 않았습니다. 본인의 작업이면 다시 로그인한 뒤 대상을 확인하고 처리하십시오. (${time} 확인)`,
  unsavedAfter: (label: string, time: string) =>
    `앞선 로그인이 끝나 ${unsavedTopic(label)} 저장되지 않았습니다. 본인의 작업이면 로그인 아이디와 대상을 확인한 뒤 다시 처리하십시오. (${time} 확인)`,
  unsavedKinds: {
    decision: '판정',
    annotation: '이름표·박스 변경',
    mask: '마스크 변경',
    photoInfo: '사진 정보 변경',
    assignment: '사진 맡기기',
    labels: '이름표 변경',
    imports: '사진 가져오기',
    training: '학습 시작',
    inspection: '검사 요청',
    designation: '운영 모델 지정',
    region: '검사 영역 변경',
    passCriterion: '자동 합격 기준 변경',
    calibration: '첫날 기준 맞춤',
    rollback: '이전 기준으로 되돌리기',
    other: '변경 요청',
  },
  dismiss: '닫기',
  warnIdle: (minutes: number) =>
    `사용하지 않은 시간이 길어 ${minutes}분 뒤 로그아웃됩니다. 계속 쓰려면 로그인 유지를 누르십시오.`,
  warnAbsolute: (minutes: number, hours: number) =>
    `로그인 최대 시간(${hours}시간)이 ${minutes}분 뒤 끝납니다. 비밀번호를 다시 입력하면 이 화면에서 이어서 쓸 수 있습니다.`,
  stay: '로그인 유지',
  renew: '로그인 연장',
  usernameHelp:
    '로그인 아이디: 로그인과 기록에 쓰며 나중에 바꿀 수 없습니다. 영문자, 숫자와 _ . @ - 만 써서 3~80자로 정하십시오. 한글과 띄어쓰기는 쓸 수 없습니다. 예: inspector-kim',
  displayNameHelp:
    '표시 이름: 화면에서 사람을 부르는 이름입니다. 한글과 띄어쓰기를 쓸 수 있고 1~80자입니다. 관리자가 나중에 바꿀 수 있고, 비워 두면 로그인 아이디를 씁니다. 예: 김검사',
  usernameInvalid:
    '이 로그인 아이디는 쓸 수 없습니다. 영문자, 숫자와 _ . @ - 만 써서 3~80자로 정하십시오. 한글과 띄어쓰기는 표시 이름에 쓰십시오.',
  usernameTaken: '이미 있는 로그인 아이디입니다. 다른 아이디를 정하십시오.',
  accountInvalid:
    '로그인 아이디와 비밀번호 형식을 확인하십시오. 비밀번호는 12자 이상이어야 합니다.',
  newPassword: '새 비밀번호',
  done: '변경 사항을 저장했습니다.',
  addTitle: '새 사용자',
  listTitle: '사용자 목록',
  colName: '사용자',
  colRole: '서버 역할',
  colState: '상태',
  colActions: '관리',
  roleAdmin: '관리자',
  roleMember: '일반 사용자',
  stateActive: '사용 중',
  stateDisabled: '사용 중지됨',
  resetAria: (name: string) => `${name}의 새 비밀번호`,
  forbidden: '관리자만 볼 수 있는 화면입니다.',
  addressNotAllowed: (addresses: readonly string[]) =>
    addresses.length
      ? `이 주소로는 로그인할 수 없습니다. 관리자가 설정한 주소로 접속하십시오: ${addresses.join(', ')}`
      : '이 주소로는 로그인할 수 없습니다. 관리자가 설정한 주소로 접속하십시오.',
  addressUnconfirmed:
    '서버가 접속 주소를 확인하지 못했습니다. 서버 관리자에게 HTTPS와 프록시 설정 확인을 요청하십시오.',
  creator: (name: string) => `처음 만든 사람 ${name}`,
  jobCreator: (name: string) => `학습 요청자 ${name}`,
  trainer: (name: string) => `최근 학습 요청자 ${name}`,
};

/** 도우미 패널과 설정 화면. 서버가 보내는 사건 문구(plan·final 등)는 서버가 정한 그대로 보인다. */
export const assistant = {
  name: '도우미',
  toggleOpen: '도우미 열기',
  toggleClose: '도우미 접기',
  toggleWaiting: '도우미 열기 (확인이 필요한 항목이 있습니다)',
  toggleRunning: '도우미 열기 (작업 중)',
  panelLabel: '도우미',
  timelineLabel: '도우미가 한 일',
  announceLabel: '도우미 진행 알림',
  intro:
    '하려는 일을 문장으로 적으면 도우미가 이 제품의 작업을 대신 진행합니다. 하는 일은 모두 아래에 표시되며 언제든 멈출 수 있습니다.',
  rules:
    '사진 파일 자체는 도우미 공급자에게 전달되지 않습니다. 사진이나 프로젝트를 삭제하는 작업은 물론, 이름표를 바꾸거나 학습을 시작하는 작업도 승인한 뒤에만 실행합니다. 승인 카드에서 대상과 변경 내용을 확인하십시오. 요청에 현장 기밀을 적지 마십시오.',
  inputLabel: '도우미에게 요청',
  inputPlaceholder: '예: 이 폴더의 사진으로 양품/불량 검사 모델을 만들어 주십시오.',
  inputHint: 'Enter로 보내고, Shift+Enter로 줄을 바꿉니다.',
  send: '보내기',
  sending: '보내는 중…',
  starters: '이렇게 요청해 보십시오',
  starterSets: {
    start: [
      { text: '이 폴더의 사진으로 양품/불량 검사 모델을 만들어 주십시오.', photos: true },
      { text: '지금 있는 프로젝트를 알려 주십시오.', photos: false },
    ],
    data: [
      { text: '사진과 이름표 현황을 알려 주십시오.', photos: false },
      { text: '사진을 가져온 뒤 양품 이름표를 제게 물어보십시오.', photos: true },
      { text: '학습을 시작해 주십시오.', photos: false },
    ],
    train: [
      { text: '학습을 시작하고 끝나면 결과를 알려 주십시오.', photos: false },
      { text: '지금 학습 진행 상황을 알려 주십시오.', photos: false },
    ],
    result: [
      { text: '검증 결과를 요약해 주십시오.', photos: false },
      { text: '이 사진 한 장을 판정해 주십시오.', photos: true },
    ],
  },
  followLabel: '단계가 끝날 때마다 해당 화면으로 안내해 주십시오',
  followHint:
    '선택하지 않으면 화면은 바뀌지 않고, 단계가 끝날 때 이동 링크만 보여 드립니다. 입력 중이거나 방금 작업했다면 선택해도 이동하지 않습니다.',
  attachTitle: '사진 첨부',
  attachHelp: '첨부 방법',
  attachLead:
    '도우미는 사용자의 컴퓨터를 읽을 수 없습니다. 사진을 미리 첨부하거나, 도우미가 요청할 때 첨부하십시오.',
  attachFolder: '폴더 선택',
  attachPhotos: '사진 선택',
  attachDrop: '폴더나 사진을 여기에 놓을 수도 있습니다.',
  attachBytes: (bytes: number) => `${num(bytes)}바이트`,
  attachSummary: (photos: number, size: string, labels: number) =>
    [
      `사진 ${num(photos)}장`,
      ...(labels ? [`이름표 파일 ${num(labels)}개`] : []),
      `${size} 첨부`,
    ].join(' · '),
  attachSkipped: (n: number) => `제외한 파일 ${num(n)}개`,
  attachList: '파일 목록',
  attachKeepFirst: '첫 사진만 남기기',
  attachFirst: '첫 사진',
  attachJson: '사진과 같은 폴더에 이름이 같은 JSON이 있으면 이름표 파일로 함께 보냅니다.',
  attachReasons: {
    hidden: '숨김 파일이나 숨김 폴더',
    not_image: '지원하지 않는 형식',
    too_large: '50 MiB 초과',
    unpaired_json: '짝이 되는 사진 없음',
  },
  attachNone: '사진 파일이 없습니다. 폴더 안에 사진(png, jpg 등)이 있는지 확인하십시오.',
  attachTooMany: (max: number) =>
    `첨부할 수 있는 ${num(max)}묶음을 넘었습니다. 한 묶음은 최대 500개 파일, 200 MiB입니다. 나누어 첨부하십시오.`,
  attachRemove: '첨부 지우기',
  attachPurposeTrain: '학습용 사진',
  attachPurposeJudge: '판정할 사진 한 장',
  attachPredictOne: '판정할 사진을 한 장만 선택하십시오.',
  uploading: (loaded: string, total: string) => `서버에 올리는 중 ${loaded} / ${total}`,
  uploadReceiving: '서버에서 첨부 파일을 확인하고 있습니다.',
  uploadCancel: '올리기 취소',
  uploadFailed: '사진을 올리지 못했습니다. 다시 시도하십시오.',
  uploadCancelled: '사진 올리기를 취소했습니다. 요청은 보내지 않았습니다.',
  startFailed: '요청을 보내지 못했습니다. 첨부한 사진이 만료되었다면 다시 첨부하십시오.',
  startRejected:
    '요청에 파일 경로나 긴 문자열, 키처럼 보이는 내용이 있어 보내지 않았습니다. 해당 부분을 빼고 다시 적으십시오.',
  loadingRun: '요청을 접수하는 중입니다…',
  stop: '도우미 멈추기',
  stopping: '멈추는 중…',
  stopNote:
    '도우미를 멈춰도 이미 접수한 작업은 계속될 수 있습니다. 해당 작업 화면에서 상태를 확인하십시오.',
  newRequest: '새 요청',
  retry: '요청 문구 불러오기',
  retryProject: (name: string) => `원래 프로젝트 열기 · ${name}`,
  retryHome: '오늘 화면에서 다시 요청',
  retryUnavailable: '원래 프로젝트를 열 수 없습니다. 프로젝트와 접근 권한을 확인하십시오.',
  retryReady:
    '이전 요청의 문구만 불러왔습니다. 앞서 접수된 작업을 확인하고 필요한 파일을 다시 첨부한 뒤 보내십시오.',
  retryBusy:
    '작성 중인 내용과 첨부를 그대로 두었습니다. 입력란과 첨부를 비운 뒤 문구를 불러오십시오.',
  draftChanged:
    '요청을 작성한 뒤 대상 프로젝트가 바뀌었습니다. 원래 화면으로 돌아가거나 내용을 지우고 다시 작성하십시오.',
  requestTarget: (name: string) => `요청 대상 · ${name}`,
  you: '요청',
  planHeading: '계획',
  runLabel: '요청 내용',
  statusRunning: '진행 중',
  statusDone: '완료',
  statusFailed: '실패',
  statusDenied: '거절됨',
  stepOn: (name: string) => `대상: 프로젝트 '${name}'`,
  stepOnNew: '대상: 새로 만든 프로젝트',
  projectQuoted: (name: string) => `프로젝트 '${name}'`,
  stepOnUnknown: '대상: 이 요청의 프로젝트',
  stepAnnounceDone: (title: string) => `${title}${particle(title, '을/를')} 마쳤습니다.`,
  stepAnnounceFailed: (title: string) => `${title}${particle(title, '을/를')} 마치지 못했습니다.`,
  stepAnnounceStart: (title: string) => `${title}${particle(title, '을/를')} 시작합니다.`,
  tool: {
    anomaly_heatmap: '이상 영역 이미지 확인',
    anomaly_auto_ok: '자동 합격 허용 변경',
    list_projects: '프로젝트 목록 확인',
    create_project: '프로젝트 만들기',
    get_project: '프로젝트 확인',
    patch_project: '프로젝트 설정 변경',
    delete_project: '프로젝트 삭제',
    import_photos: '사진 가져오기',
    list_photos: '사진과 이름표 확인',
    photo_thumbnail: '사진 미리보기 확인',
    patch_photo: '사진 이름표 변경',
    bulk_move: '선택한 사진 이름표 변경',
    delete_photo: '사진 삭제',
    delete_photos: '선택한 사진 삭제',
    create_label: '이름표 만들기',
    rename_label: '이름표 이름 변경',
    delete_label: '이름표 삭제',
    start_training: '모델 학습 시작',
    get_job: '작업 진행 확인',
    cancel_job: '작업 중지',
    model_results: '검증 결과 확인',
    predict: '단일 사진 판정',
    put_annotation: '사진의 박스 저장',
    detection_original: '원본 사진 확인',
    put_mask: '불량 마스크 저장',
    get_mask: '불량 마스크 확인',
    mask_overlay: '분할 결과 이미지 확인',
    inspection_folders: '등록 폴더 확인',
    inspect_uploaded: '첨부 사진 검사',
    inspect_folder: '등록 폴더 검사',
    list_inspections: '검사 기록 확인',
    inspection_status: '검사 진행 확인',
    cancel_inspection: '검사 중지',
    start_watch: '실시간 검사 시작',
    watch_control: '실시간 검사 일시 정지·다시 시작',
    archive_inspection: '검사 보관',
    delete_inspection: '보관한 검사 삭제',
    inspection_results: '사진별 검사 결과 확인',
    decisions: '결정 기록 확인',
    search_decisions: '결정 기록 검색',
    operation_day: '서버의 검사 날짜 확인',
    operation_trends: '운영 추이 확인',
    inspection_image: '검사 사진 확인',
    review_inspection: '재검 사진 판정 확정',
    review_region: '검사 영역 판정',
    confirm_line: '라인 검사 판정 확정 또는 되돌리기',
    inspection_csv: '검사 결과 파일 내려받기',
    download_report: '보고서 내려받기',
    export_labels: '이름표 내려받기',
    export_snapshot: '저장한 시점 사진 목록 내려받기',
    copy_inspection: '판정별 폴더로 사진 복사',
    download_model_package: '모델 패키지 내려받기',
    training_preflight: '학습 시작 전 GPU 메모리 점검',
    candidate_training_estimate: '후보 학습 시간 어림',
    describe_model: '모델 이름·메모 변경',
    undo_inspection: '사진 확정 되돌리기',
    mask_labelme: '영역 표시 LabelMe 내려받기',
  } as Record<string, string>,
  jobImport: '사진 가져오기 상태',
  jobTraining: '모델 학습 상태',
  unknownTool: '서버 작업',
  labelAlias: (n: number) => `이름표 ${n}`,
  results: {
    projects: (n: number) => `프로젝트 ${num(n)}개를 확인했습니다.`,
    created: '새 프로젝트를 만들었습니다.',
    project: (photos: number, models: number, labels: number) =>
      `사진 ${num(photos)}장 · 모델 ${num(models)}개 · 이름표 ${num(labels)}개`,
    normalLabel: (label: string) => `양품 이름표: ${label}`,
    deleted: '삭제했습니다.',
    accepted: '서버가 요청을 접수했습니다.',
    photos: (total: number, unlabeled: number) =>
      `사진 ${num(total)}장 · 이름표 없는 사진 ${num(unlabeled)}장`,
    split: (train: number, val: number, test: number) =>
      `학습 ${num(train)}장 · 검증 ${num(val)}장 · 시험 ${num(test)}장`,
    modelDescribed: '모델의 이름과 메모를 저장했습니다.',
    preflight: (status: string | null) =>
      status === 'fits'
        ? '시작 전 점검 결과 예상 사용량은 GPU 메모리에 들어갑니다. 학습은 시작하지 않았습니다.'
        : status === 'insufficient'
          ? '시작 전 점검 결과 메모리가 모자랍니다. 학습은 시작하지 않았습니다.'
          : status === 'cpu'
            ? '이 서버는 CPU로 학습하므로 GPU 메모리 점검은 생략했습니다. 학습은 시작하지 않았습니다.'
            : '시작 전 점검: 이 모델은 메모리를 미리 계산하지 않습니다.',
    candidateEstimate: (seconds: number | null) =>
      seconds === null
        ? '같은 조건으로 끝난 학습 기록이 없어 시간을 어림하지 않았습니다.'
        : `같은 조건으로 끝난 학습 기록으로 어림하면 약 ${Math.max(1, Math.round(seconds / 60))}분입니다.`,
    labelCount: (label: string, n: number) => `${label} ${num(n)}장`,
    boxes: (reviewed: number, total: number) => `확인한 사진 ${num(reviewed)}장 / ${num(total)}장`,
    boxCount: (label: string, n: number) => `${label} 박스 ${num(n)}개`,
    accuracy: (correct: number, total: number, pct: string | null, unit: string) =>
      `${unit} 사진 ${num(total)}장 중 ${num(correct)}장을 맞혔습니다${pct === null ? '' : ` (${pct})`}.`,
    mistakes: (n: number) => `틀린 사진 ${num(n)}장`,
    selectionUsed: '모델 선정에 쓴 검증 사진이므로 실제보다 좋게 보일 수 있습니다.',
    detectFound: (
      label: string,
      found: number | null,
      missed: number | null,
      wrong: number | null,
    ) =>
      `${label} · 찾음 ${found ?? '미측정'} · 놓침 ${missed ?? '미측정'} · 잘못 찾음 ${wrong ?? '미측정'}`,
    verdict: { OK: '합격', NG: '불합격', REVIEW: '재검' } as Record<string, string>,
    judged: (verdict: string, label: string | null, confidence: number | null) =>
      `판정 ${verdict}${label ? ` · '${label}'` : ''}${confidence === null ? '' : ` · 확신도 ${confidencePercent(confidence)}%`}`,
    done: '완료했습니다.',
    maskSaved: '불량 마스크를 저장했습니다.',
    inspection: {
      folders: (input: number, output: number) =>
        `등록 폴더: 입력 ${num(input)}개 · 보관 ${num(output)}개`,
      list: (n: number) => `이번에 검사 기록 ${num(n)}건을 확인했습니다.`,
      started:
        '검사 시작 요청을 접수했습니다. 검사 화면에서 처리한 장수와 확인 대기를 확인하십시오.',
      progress: (state: string, processed: number, total: number) =>
        `${state} · ${num(total)}장 중 ${num(processed)}장 처리`,
      review: (n: number) => `확인 대기 ${num(n)}장`,
      counts: (label: string, n: number) => `${label} ${num(n)}장`,
      rows: (n: number, total: number | null) =>
        total != null && total > n
          ? `조건에 맞는 사진 ${num(total)}장 중 이번에 ${num(n)}장을 확인했습니다.`
          : `이번에 검사 결과 ${num(n)}장을 확인했습니다.`,
      records: (n: number, search: boolean) =>
        `이번에 ${search ? '검색 결과' : '결정 기록'} ${num(n)}건을 확인했습니다.`,
      more: '다음 쪽에 기록이 더 있습니다.',
      mayContinue: '다음 쪽에 기록이 더 있는지 확인하십시오.',
      missingCount: '이번에 조회한 수량을 확인할 수 없습니다.',
      undone: '확정을 되돌렸습니다. 이 사진은 다시 재검 대기이며, 되돌린 기록이 남았습니다.',
      stopped: '검사를 중지했습니다.',
      copied: '판정별 폴더로 복사했습니다.',
      state: {
        accepted: '접수됨',
        running: '검사 중',
        paused: '일시 정지',
        needs_review: '재검토 필요',
        stopping: '중지하는 중',
        completed: '완료',
        aborted: '중지됨',
        failed: '실패',
      } as Record<string, string>,
    },
    saved: '저장했습니다.',
    seen: '서버 안에서 사진을 확인했습니다. 사진 자체는 도우미에게 전달되지 않습니다.',
    failed: (status: number | null) =>
      status === null
        ? '서버가 요청을 처리하지 못했습니다. 작업 화면에서 상태를 확인한 뒤 다시 요청하십시오.'
        : status === 403
          ? '이 작업은 허용되지 않아 실행하지 않았습니다.'
          : status === 404
            ? '대상을 찾지 못했습니다. 이름을 확인한 뒤 다시 요청하십시오.'
            : status === 409
              ? '현재 상태에서는 이 작업을 실행할 수 없습니다.'
              : status === 412
                ? '확인한 뒤 대상이 바뀌어 실행하지 않았습니다.'
                : status === 422
                  ? '요청 내용이 올바르지 않아 실행하지 못했습니다.'
                  : `서버가 요청을 처리하지 못했습니다. 잠시 후 다시 요청하십시오. 계속되면 관리자에게 오류 번호(${status})를 알리십시오.`,
  },
  stage: {
    waiting: '대기 중',
    preparing: '준비 중',
    training: '학습 중',
    indexing: '결과 정리 중',
    finishing: '마무리 중',
  } as Record<string, string>,
  jobState: {
    queued: '대기 중',
    running: '진행 중',
    stopping: '중지하는 중',
    stopped: '중지됨',
    done: '완료',
    failed: '실패',
  } as Record<string, string>,
  progressLabel: '작업 진행',
  epochs: (round: number, total: number) => `${num(round)} / ${num(total)}회차`,
  longJobNote:
    '서버에서 계속 진행됩니다. 이 패널을 접거나 다른 화면으로 이동해도 되고, 끝나면 이 목록에 결과가 표시됩니다.',
  stopTraining: '학습 중지',
  stoppingTraining: '중지 요청 중…',
  stopTrainingFailed: '학습을 중지하지 못했습니다. 학습 화면에서 확인하십시오.',
  open: {
    data: '사진과 이름표 보기',
    train: '학습 진행 보기',
    result: '결과 보기',
    'operate/inspect': '검사 보기',
    'operate/records': '결정 기록 보기',
    'operate/trends': '운영 추이 보기',
    'operate/model': '운영 모델 보기',
    'result/package': '패키지 만들기 화면 보기',
    'settings#pass-targets': '자동 합격 기준 보기',
    'settings#second-check': '두 사람 확인 보기',
    'operate/drift': '변화 감지 보기',
    'settings#project-access': '프로젝트 접근 보기',
    'settings#project-members': '사람과 역할 보기',
  },
  navigated: (screen: string) => `${screen} 화면으로 이동했습니다.`,
  files: {
    heading: '사진이 필요합니다',
    history: '사진 첨부 기록',
    closed: '첨부 요청이 끝났습니다.',
    lead: (purpose: 'import_photos' | 'predict') =>
      purpose === 'predict'
        ? '도우미가 판정할 사진 한 장을 요청했습니다. 파일 이름을 확인하고 첨부하십시오.'
        : '도우미가 프로젝트에 넣을 사진을 요청했습니다. 폴더나 사진을 선택하고 첨부하십시오.',
    send: '첨부하고 계속',
    sending: '올리는 중…',
    attached: '사진을 첨부했습니다. 도우미가 작업을 이어 갑니다.',
    attachedCount: (n: number) => `사진 묶음 ${num(n)}개를 첨부했습니다.`,
    sendFailed:
      '파일을 첨부하지 못했습니다. 요청이 만료되었거나 실행이 끝났을 수 있습니다. 다시 시도하십시오.',
  },
  question: {
    heading: '도우미가 묻습니다',
    history: '질문 기록',
    closed: '답변을 받기 전에 요청이 끝났습니다.',
    answerLabel: '답변',
    send: '답변 보내기',
    choices: '이름표에서 고르기',
    answered: (text: string) => `답변: ${text}`,
    sendFailed: '답변을 보내지 못했습니다. 이미 처리되었거나 실행이 끝났을 수 있습니다.',
  },
  approval: {
    heading: '승인이 필요합니다',
    blocked: '이 요청은 승인할 수 없습니다',
    pastMissing: '당시 요청의 대상이나 변경 내용을 확인할 수 없습니다.',
    history: '승인 기록',
    requestHistory: '요청 내용',
    closed: '승인 요청이 끝났습니다.',
    expired: '이 요청을 보낸 로그인이 끝나 작업을 실행하지 않았습니다. 새로 요청하십시오.',
    refused: '서버가 요청을 거부하여 작업을 실행하지 않았습니다.',
    waiting: '서버에서 아직 결정을 기다리고 있습니다. 요청 내용을 다시 확인하십시오.',
    checking: '결정이 접수되었는지 아직 알 수 없습니다. 서버에서 처리 상태를 확인하고 있습니다.',
    approve: '승인하고 실행',
    reject: '거절',
    approved: '승인했습니다.',
    rejected: '거절했습니다. 이 작업은 실행하지 않았습니다.',
    sendFailed: '결정을 보내지 못했습니다. 이미 처리되었거나 실행이 끝났을 수 있습니다.',
    inspectionCancel:
      '진행 중인 검사를 중지합니다. 처리한 사진의 결과는 남고, 나머지 사진은 판정되지 않습니다.',
    inspectionCopy:
      '검사 결과를 판정별 폴더로 복사합니다. 요청마다 새 하위 폴더를 만들고, 나중에 판정이 바뀌면 사본도 현재 판정의 폴더로 옮깁니다.',
    projectDelete: (photos: number | null, models: number | null) =>
      `프로젝트 전체를 삭제합니다. 사진 ${photos ?? '?'}장과 모델 ${models ?? '?'}개가 함께 사라집니다.`,
    photosDelete: (n: number, total: number | null) =>
      `선택한 사진 ${num(n)}장을 삭제합니다${total === null ? '' : ` (프로젝트 사진 ${num(total)}장 중)`}.`,
    photoDelete: (total: number | null) =>
      `사진 1장을 삭제합니다${total === null ? '' : ` (프로젝트 사진 ${num(total)}장 중)`}.`,
    labelDelete: (label: string) => `빈 이름표 '${label}'${particle(label, '을/를')} 삭제합니다.`,
    generic: (title: string) => `${title} 작업을 실행합니다.`,
    irreversible: '삭제한 뒤에는 복구할 수 없습니다.',
    scope: (project: string) => `대상: ${project}`,
    pending: '결정을 기다리는 중입니다.',
    goTo: (n: number) => `확인이 필요한 항목 ${num(n)}건으로 이동`,
  },
  final: {
    heading: '도우미의 답변',
  },
  endings: {
    cancelled: {
      title: '도우미를 멈췄습니다',
      body: '이미 접수된 작업은 서버에서 계속될 수 있습니다. 해당 작업의 화면에서 진행 상태를 확인하십시오.',
    },
    budget: {
      title: '실행 한도에 도달했습니다',
      memberBody:
        '관리자가 정한 실행 한도에 도달해 멈췄습니다. 요청을 나누어 다시 보내십시오. 한도를 바꾸려면 관리자에게 요청하십시오.',
      adminBody:
        '설정한 단계·토큰·시간 한도에 도달해 멈췄습니다. 설정 화면에서 한도를 조정할 수 있습니다.',
    },
    interrupted: {
      title: '서버가 다시 시작되어 중단되었습니다',
      body: '접수된 작업의 결과를 화면에서 확인한 뒤 새 요청을 보내십시오.',
    },
    session: {
      title: '로그인이 끝나 도우미가 멈췄습니다',
      body: '다시 로그인한 뒤에도 이 기록은 그대로 보입니다. 이미 접수된 작업은 서버에서 계속될 수 있으니 확인한 뒤 새 요청을 보내십시오.',
    },
    rejected: {
      title: '승인하지 않아 멈췄습니다',
      body: '거절한 작업은 실행하지 않았습니다. 앞서 완료한 작업은 유지됩니다.',
    },
    operationChanged: {
      title: '서버 폴더나 검사 상태가 바뀌었습니다',
      body: '요청한 작업을 실행하지 않았습니다. 폴더 등록과 최신 검사 기록을 확인한 뒤 다시 요청하십시오.',
    },
    operationUnavailable: {
      title: '검사 대상이나 요청한 작업을 확인할 수 없습니다',
      body: '요청한 작업을 실행하지 않았습니다. 검사 목록에서 검사 이름과 진행 상태를 확인하십시오.',
    },
    ambiguousFolder: {
      title: '서버 폴더를 이름으로 구별할 수 없습니다',
      adminBody:
        '작업을 시작하지 않았습니다. 서버 폴더에서 경로를 대조한 뒤 ‘이름 변경’을 눌러 등록 이름이나 판정별 복사 폴더 표시 이름을 고치십시오.',
      memberBody:
        '작업을 시작하지 않았습니다. 관리자에게 서버 폴더의 이름 변경을 요청하십시오. 바뀐 이름과 검사 대상을 확인한 뒤 다시 요청하십시오.',
    },
    operationFolder: {
      title: '검사에 사용할 서버 폴더를 확인할 수 없습니다',
      adminBody:
        '작업을 시작하지 않았습니다. 서버 폴더에서 등록 이름과 경로, 읽기·쓰기 권한을 확인하십시오.',
      memberBody:
        '작업을 시작하지 않았습니다. 등록 이름을 확인하고 서버 관리자에게 경로와 읽기·쓰기 권한 확인을 요청하십시오.',
    },
    operationWatchModel: {
      title: '실시간 검사를 시작하지 않았습니다',
      body: '실시간 검사에는 현재 운영 모델을 사용합니다. 모델 탭에서 운영 모델을 확인하십시오.',
    },
    operationWatchBusy: {
      title: '이 폴더는 이미 실시간 검사에 사용 중입니다',
      body: '새 검사를 시작하지 않았습니다. 검사 목록에서 이 폴더를 지켜보는 검사를 확인하십시오.',
    },
    operationIncomplete: {
      title: '처리한 사진 수와 복사한 사진 수가 다릅니다',
      body: '검사 원본과 판정별 복사 폴더를 대조하십시오. 이미 만든 사본은 남아 있습니다. 다시 요청하면 새 하위 폴더가 생깁니다.',
    },
    operationReview: {
      title: '재검토할 사진이 있어 복사하지 않았습니다',
      body: '검사 화면에서 재검토가 필요한 사진을 다시 판정한 뒤 복사를 요청하십시오.',
    },
    decisionChanged: {
      title: '판정이나 검사 기준이 바뀌었습니다',
      body: '요청한 판정을 적용하지 않았습니다. 최신 기록을 확인한 뒤 다시 요청하십시오.',
    },
    decisionClaimed: {
      title: '다른 사람이 검토 중입니다',
      body: '해당 판정을 바꾸지 않았습니다. 검토가 끝난 뒤 최신 기록을 확인하십시오.',
    },
    decisionSecondCheck: {
      title: '두 사람 확인을 기다리는 사진입니다',
      body: '해당 판정을 바꾸지 않았습니다. 두 번째 확인은 검토 화면에서 사진을 직접 보고 하십시오. 도우미는 두 번째 확인 대상 사진의 판정을 기록하지 않습니다.',
    },
    decisionImage: {
      title: '사진과 검사 기록을 대조할 수 없습니다',
      body: '해당 판정을 바꾸지 않았습니다. 사진 원본과 최신 기록을 확인하십시오.',
    },
    drawingUnavailable: {
      title: '저장할 박스를 모두 표시할 수 없습니다',
      body: '사진과 이름표에서 박스의 수와 위치를 확인하십시오.',
    },
    operationArchiveFirst: {
      title: '검사 기록을 먼저 보관하십시오',
      body: '검사 목록에서 보관한 뒤에 삭제할 수 있습니다.',
    },
    operationInspectionDeleted: {
      title: '이미 삭제한 검사입니다',
      body: '작업을 실행하지 않았습니다. 검사 목록에서 다른 검사를 선택하십시오.',
    },
    decisionUnavailable: {
      title: '판정 대상이나 변경 내용을 확인할 수 없습니다',
      body: '판정을 적용하지 않았습니다. 검사와 사진, 판정 내용을 확인한 뒤 다시 요청하십시오.',
    },
    decisionBlocked: {
      title: '처리하지 못한 사진입니다',
      body: '처리하지 못한 사진은 합격으로 확정할 수 없습니다. 원본을 확인한 뒤 다시 검사하십시오.',
    },
    reindexChanged: {
      title: '확인한 뒤 사진 폴더나 프로젝트가 바뀌었습니다',
      adminBody:
        '색인을 변경하지 않았습니다. 현재 사진과 백업을 대조하고 변경 내용을 다시 확인하십시오.',
      memberBody: '색인을 변경하지 않았습니다. 관리자에게 사진 폴더와 백업의 대조를 요청하십시오.',
    },
    photoCheckFailed: {
      title: '사진 폴더나 보관한 원본을 확인할 수 없습니다',
      adminBody:
        '사진 원본에서 사진 폴더를 확인하고 백업과 대조하십시오. 원인을 확인할 때까지 재색인하지 마십시오.',
      memberBody: '관리자에게 사진 폴더와 백업의 대조를 요청하십시오.',
    },
    reindexBusy: {
      title: '사진을 사용하는 작업이 진행 중입니다',
      body: '재색인하지 않았습니다. 작업이 끝난 뒤 다시 요청하십시오.',
    },
    settingsChanged: {
      title: '확인한 프로젝트나 설정이 바뀌었습니다',
      body: '해당 설정을 저장하지 않았습니다. 현재 값을 확인한 뒤 다시 요청하십시오.',
    },
    sameSettings: {
      title: '현재 설정과 같습니다',
      body: '바꿀 값이 없어 저장하지 않았습니다.',
    },
    settingsIncomplete: {
      title: '적용할 설정을 확인할 수 없습니다',
      body: '이 설정은 변경하지 않았습니다. 항목과 값을 확인한 뒤 다시 요청하십시오.',
    },
    webhookChanged: {
      title: '통보 설정이나 전송 대기 내역이 바뀌었습니다',
      body: '통보 설정을 변경하지 않았습니다. 수신 주소와 전송 대기 수를 확인한 뒤 다시 요청하십시오.',
      link: '통보 설정 확인',
    },
    webhookMissing: {
      title: '먼저 통보 주소를 설정하십시오',
      body: '통보 설정에서 수신 주소를 저장하고 발급받은 서명 암호를 수신 서버에 적용하십시오. 도우미는 서명 암호를 발급하지 않습니다.',
    },
    webhookDisabled: {
      title: '결정 통보가 이미 꺼져 있습니다',
      body: '설정을 변경하지 않았습니다. 통보 설정에서 전송을 보류한 운영 알림이 있는지 확인하십시오.',
    },
    webhookInvalid: {
      title: '통보 주소를 저장하지 않았습니다',
      body: '사용자 이름이나 암호가 없는 HTTPS 수신 주소를 확인하십시오. 사내망 주소는 설치 관리자에게 허용 목록을 확인해 달라고 요청하십시오.',
    },
    gpuChanged: {
      title: 'GPU 설정이 바뀌어 저장하지 않았습니다',
      body: '저장된 설정이나 보이는 장치가 바뀌었습니다. 관리 → GPU에서 현재 값을 확인한 뒤 다시 요청하십시오.',
      link: 'GPU 설정 확인',
    },
    gpuCpuOnly: {
      title: 'GPU 설정을 변경하지 않았습니다',
      body: '이 서버는 CPU로 학습합니다. GPU 선택과 동시 학습 수는 적용되지 않습니다. 관리 → GPU에서 서버 상태를 확인하십시오.',
    },
    labelFolderUnavailable: {
      title: '이름표를 가져올 서버 폴더를 확인할 수 없습니다',
      adminBody:
        '이름표를 가져오지 않았습니다. 서버 폴더에서 등록 이름과 입력 경로를 확인하십시오. 같은 경로에 새 폴더를 만들었다면 다시 등록한 뒤 미리 보십시오.',
      memberBody:
        '이름표를 가져오지 않았습니다. 등록이 해제됐거나 폴더가 바뀌었는지 관리자에게 확인을 요청하십시오. 등록과 경로를 확인한 뒤 다시 미리 보십시오.',
      link: '서버 폴더 확인',
    },
    labelPreviewChanged: {
      title: '미리 본 이름표를 적용하지 않았습니다',
      body: '미리보기가 만료되었거나 자료 또는 설정이 달라졌습니다. 새로 요청하고 같은 자료와 확인 상태로 다시 미리 보십시오.',
    },
    inspectionFilesMissing: {
      title: '검사할 사진을 확인할 수 없습니다',
      body: '검사를 시작하지 않았습니다. 새로 요청하고 검사할 사진을 다시 첨부하십시오.',
    },
    inspectionRefused: {
      title: '검사를 시작하지 않았습니다',
      body: '불량 위치를 확인하고 모델을 다시 학습하십시오.',
    },
    inspectionModelMissing: {
      title: '요청한 모델을 찾을 수 없습니다',
      body: '검사를 시작하지 않았습니다. 운영의 모델 탭에서 사용할 모델을 확인한 뒤 다시 요청하십시오.',
    },
    openFirst: {
      title: '이전 버전의 기록을 먼저 정리해야 합니다',
      body: '바꾼 내용은 없습니다. 프로젝트의 운영 현황을 열어 정리가 끝난 뒤 다시 요청하십시오.',
    },
    gpuUnavailable: {
      title: '학습에 사용할 GPU를 확인할 수 없습니다',
      body: '설정을 변경하지 않았습니다. 관리 → GPU에서 서버가 사용할 수 있는 장치와 번호를 확인한 뒤 다시 요청하십시오.',
    },
    validationOnly: {
      title: '시험 사진을 사용하지 않았습니다',
      body: '선택한 모델을 비교하려면 따로 둔 시험 사진을 사용해야 합니다. 검증 성적만 보려면 모델 목록의 ‘기록된 평가’를 확인하십시오.',
    },
    notComparable: {
      title: '같은 사진으로 비교할 수 있는 모델을 확인하십시오',
      body: '모델 목록에서 학습을 마치고 사진 구성 기호가 같은 모델을 2~5개 선택하십시오.',
    },
    smartTask: {
      title: '이 프로젝트에서는 스마트 라벨을 지원하지 않습니다',
      body: '불량 위치 검출 또는 불량 영역 분할 프로젝트를 열고 다시 요청하십시오.',
    },
    smartEngine: {
      title: '스마트 라벨 엔진을 사용할 수 없습니다',
      body: '관리자에게 설치 상태를 확인해 달라고 요청하십시오. 사진과 이름표에서 직접 표시할 수 있습니다.',
    },
    embeddingInactive: {
      title: '중지할 특징 계산을 찾을 수 없습니다',
      body: '현재 프로젝트의 작업인지, 이미 끝난 작업인지 확인하십시오.',
    },
    embeddingUnknown: {
      title: '특징 계산 결과를 확인할 수 없습니다',
      body: '같은 요청을 보내기 전에 이 대화에서 도우미에게 최신 상태를 물어 확인하십시오.',
    },
    readingTask: {
      title: '문자 읽기 프로젝트를 여십시오',
      body: '현재 프로젝트는 문자 읽기를 지원하지 않습니다. 프로젝트 목록에서 문자 읽기 프로젝트를 열고 다시 요청하십시오.',
    },
    readingDraftChanged: {
      title: '문자 영역 초안이 바뀌었거나 만료되었습니다',
      body: '사진과 이름표에서 최신 초안을 확인한 뒤 다시 요청하십시오.',
    },
    readingEngine: {
      title: '선택한 문자 읽기 모델이 설치되지 않았습니다',
      body: '설치된 검출기와 인식기를 선택하거나 관리자에게 필요한 모델의 설치를 요청하십시오.',
    },
    readingTraining: {
      title: '문자 읽기 추가 학습 환경이 설치되지 않았습니다',
      body: '추가 학습을 시작하지 않았습니다. 관리자에게 학습 환경 설치를 요청하십시오.',
    },
    restorationEngine: {
      title: '사진 복원 학습 환경이 설치되지 않았습니다',
      body: '사진 쌍 복원 학습을 시작하지 않았습니다. 관리자에게 사진 복원 학습 환경 설치를 요청하십시오.',
    },
    restorationTask: {
      title: '이 프로젝트에서는 사진 쌍 복원 학습을 할 수 없습니다',
      body: '사진 복원 프로젝트나 분류, 불량 위치 검출 또는 불량 영역 분할 프로젝트를 열고 다시 요청하십시오.',
    },
    recipeTask: {
      title: '이 프로젝트에서는 보정 전처리를 지원하지 않습니다',
      body: '분류, 불량 위치 검출 또는 불량 영역 분할 프로젝트를 열고 다시 요청하십시오.',
    },
    recipeSize: {
      title: '사진을 확대할 수 없습니다',
      body: '불량 위치 검출과 불량 영역 분할에는 원본 크기를 유지하는 보정 방법을 선택하십시오.',
    },
    deletionUnavailable: {
      title: '삭제할 사진 목록을 확인할 수 없습니다',
      body: '이 요청으로 사진을 삭제하지 않았습니다. 사진과 이름표에서 대상이 남아 있는지 확인한 뒤 중복 없이 다시 요청하십시오.',
    },
    attachmentChanged: {
      title: '승인한 첨부 파일과 달라 작업하지 않았습니다',
      body: '파일을 다시 선택한 뒤 사진 수와 파일 이름을 확인하고 승인하십시오.',
    },
    prelabelUnavailable: {
      title: '현재 사진의 사전 박스를 검수하지 않았습니다',
      body: '사진과 이름표에서 최신 제안과 저장한 박스를 확인한 뒤 다시 요청하십시오.',
    },
    transcriptChanged: {
      title: '승인을 요청한 전사와 달라 확정하지 않았습니다',
      body: '결과 확인에서 최신 전사를 확인한 뒤 다시 요청하십시오.',
    },
    transcriptUnavailable: {
      title: '확정할 전사를 확인할 수 없습니다',
      body: '결과 확인에서 전사를 임시 저장한 뒤 다시 요청하십시오.',
    },
    roleNotRequested: {
      title: '요청에 없는 권한은 바꾸지 않았습니다',
      body: '역할을 바꾸려면 적용할 계정과 역할 이름을 지정하십시오. 팀 전체에 적용하려면 공유 범위와 기본 역할을 직접 지정하십시오.',
    },
    directionNotRequested: {
      title: '방향 표시를 켜지 않았습니다',
      body: '방향 표시를 켜려면 요청에 명시하십시오. 이름만 바꾸려면 새 프로젝트 이름을 입력하십시오.',
    },
    labelInUse: {
      title: '사용 중인 이름표는 삭제할 수 없습니다',
      body: '이름표와 사진은 그대로입니다. 사진과 이름표에서 이 이름표를 쓰는 사진과 표시를 확인하십시오.',
    },
    labelUnavailable: {
      title: '이름표를 바꾸지 않았습니다',
      body: '사진과 이름표에서 등록된 이름을 확인하십시오. 새 이름은 다른 이름표의 현재 이름이나 이전 이름과 겹치지 않아야 합니다.',
    },
    goodLabelUnread: {
      title: '양품 이름표 지정을 해제하지 않았습니다',
      body: '이 요청으로 이름표와 프로젝트 설정을 변경하지 않았습니다.',
    },
    normalLabelMissing: {
      title: '양품 이름표를 찾을 수 없습니다',
      body: '이 요청으로 프로젝트 설정을 변경하지 않았습니다. 사진과 이름표에서 등록된 이름표를 확인한 뒤 다시 요청하십시오.',
    },
    destinationChanged: {
      title: '도우미 연결이 바뀌어 멈췄습니다',
      body: '해당 작업 화면에서 이미 처리한 단계를 확인한 뒤 요청을 보낼 곳과 내용을 다시 확인하십시오.',
    },
    readOnly: {
      title: '조회 요청이라 바꾸지 않았습니다',
      body: '조회 요청에서는 사진, 이름표, 설정을 바꾸지 않습니다. 바꿀 내용이 있으면 무엇을 어떻게 바꿀지 새 요청으로 직접 요청하십시오.',
    },
    settingUnavailable: {
      title: '프로젝트 설정을 변경하지 않았습니다',
      body: '현재 프로젝트에서 확인할 수 없는 설정입니다. 프로젝트와 변경할 항목을 확인한 뒤 다시 요청하십시오.',
    },
    stale: {
      title: '대상이 바뀌어 실행하지 않았습니다',
      body: '확인한 뒤 프로젝트가 바뀌었습니다. 현재 상태를 확인한 뒤 새로 요청하십시오.',
    },
    forbidden: {
      title: '허용되지 않는 작업입니다',
      body: '이 계정의 권한이나 이 요청의 범위를 벗어나 해당 작업을 실행하지 않았습니다. 선택한 프로젝트를 확인하고 필요한 권한은 프로젝트 담당자에게 요청하십시오.',
    },
    conflict: {
      title: '현재 상태에서는 작업을 계속할 수 없습니다',
      body: '작업 대상과 진행 중인 작업을 확인하십시오. 다른 작업이 진행 중이면 그 작업이 끝난 뒤 다시 요청하십시오.',
    },
    invalid: {
      title: '요청을 수행할 수 없습니다',
      body: '도우미가 만든 작업 내용이 올바르지 않았습니다. 요청을 더 구체적으로 적어 다시 보내십시오.',
    },
    unconfirmedAction: {
      title: '요청한 작업은 실행하지 않았습니다',
      body: '모델의 질문에 실행 기록과 맞지 않는 완료 안내가 있습니다. 해당 화면에서 처리 상태를 확인하십시오.',
    },
    replyFormat: {
      title: '도우미의 응답을 읽을 수 없습니다',
      body: '모델의 질문이나 답변을 읽을 수 없어 중단했습니다. 작업 기록을 확인한 뒤 다시 요청하십시오.',
    },
    provider: {
      title: '도우미 연결에 문제가 생겼습니다',
      body: '도우미 공급자와 통신하지 못했거나 응답을 받지 못했습니다. 잠시 후 다시 시도하십시오. 계속되면 관리자에게 알리십시오.',
    },
    other: {
      title: '요청을 수행할 수 없어 멈췄습니다',
      body: '위 목록에서 처리한 단계를 확인한 뒤 다시 요청하십시오. 계속되면 관리자에게 알리십시오.',
    },
  },
  unconfigured: {
    title: '도우미 연결이 필요합니다',
    adminBody: '도우미 설정에서 사내 설치 모델 또는 외부 공급자를 연결한 뒤 다시 확인하십시오.',
    memberBody: '관리자에게 도우미 연결을 요청한 뒤 다시 확인하십시오.',
    openSettings: '도우미 설정 열기',
  },
  connection: {
    lost: '서버와 연결이 끊겼습니다. 다시 연결하는 중입니다. 서버에서 진행 중인 작업은 계속됩니다.',
    resumed: '서버와 다시 연결했습니다.',
    gone: '이 요청의 기록을 찾을 수 없습니다. 지난 요청 목록을 확인하십시오.',
  },
  past: {
    title: '지난 요청',
    empty: '아직 요청한 기록이 없습니다.',
    open: '열기',
    openLabel: (text: string) => `지난 요청 열기: ${text}`,
    current: '현재 보는 기록',
    states: {
      running: '진행 중',
      question: '답변 대기',
      files: '파일 첨부 대기',
      approval: '승인 대기',
      done: '응답 완료',
      budget: '한도 도달',
      cancelled: '멈춤',
      failed: '중단',
      interrupted: '서버 재시작으로 중단',
    } as Record<string, string>,
    viewing: '지난 기록을 보고 있습니다.',
    back: '현재로 돌아가기',
    more: '더 보기',
    loadFailed: '지난 요청을 불러오지 못했습니다.',
    reading: '지난 요청을 불러오는 중입니다…',
    expired: '이 기록을 열 수 없습니다. 프로젝트 접근 권한과 지난 요청 목록을 확인하십시오.',
    pageLabel: '지난 요청 쪽 이동',
    pageRange: (start: number, end: number) =>
      start === end ? `최근 순 ${num(start)}번째` : `최근 순 ${num(start)}~${num(end)}번째`,
    newer: '이전 쪽',
    older: '다음 쪽',
    noProject: '프로젝트 미지정',
    missingProject: '프로젝트 이름 확인 불가',
    missingTime: '요청 시각 확인 불가',
    missingText: '요청 내용 확인 불가',
    missingState: '상태 확인 불가',
    reload: '지난 요청 새로 고침',
  },
  settingsLink: '도우미 설정',
  settings: {
    title: '도우미 설정',
    lead: '도우미가 사용할 회사 API 연결과 한도를 정합니다. 관리자만 바꿀 수 있습니다.',
    forbidden: '관리자만 볼 수 있는 화면입니다.',
    loadFailed: '설정을 불러오지 못했습니다.',
    back: '오늘로',
    status: '연결 상태',
    configured: '키가 설정되어 있습니다.',
    configuredModel: (model: string) => `키가 설정되어 있습니다. 사용 모델: ${model}`,
    notConfigured: '키가 설정되어 있지 않습니다. 도우미를 쓸 수 없습니다.',
    keyTitle: '회사 API 키',
    keyLabel: '새 API 키',
    keyHelp:
      '저장하면 서버에만 보관되고 다시 표시되지 않습니다. 교체하려면 새 키를 입력해 저장하십시오. 비워 두고 저장하면 기존 키를 그대로 씁니다.',
    keyPlaceholder: '키를 붙여 넣으십시오',
    keyEnvNote: '서버 환경 변수로 키를 공급한 경우에는 저장한 키가 없어도 연결됩니다.',
    modelTitle: '모델',
    modelLabel: '사용할 모델',
    modelHelp: '서버가 허용한 모델만 고를 수 있습니다.',
    budgetTitle: '실행 한도',
    budgetHelp: '한 번의 요청이 이 한도에 닿으면 도우미가 멈춥니다.',
    steps: '최대 단계 수',
    tokens: '최대 토큰 수',
    seconds: '최대 시간(초)',
    privacyTitle: '외부로 나가는 정보',
    filenames: '사진 파일명을 도우미 공급자에게 보낼 수 있게 허용',
    filenamesHelp:
      '기본은 허용하지 않으며, 파일명은 [사진]으로 바꿔 전달합니다. 사진 파일 자체는 어떤 설정에서도 전달되지 않습니다.',
    save: '설정 저장',
    saving: '저장하는 중…',
    saved: '설정을 저장했습니다.',
    keySaved: '설정과 키를 저장했습니다. 키는 다시 표시되지 않습니다.',
    saveFailed: '설정을 저장하지 못했습니다. 값의 범위를 확인하십시오.',
    range: (min: number, max: number) => `${min}~${max}`,
    usageTitle: '사용량',
    usageLead: '모든 사용자의 누적 실행 수와 기록된 토큰 수입니다. 연결 시험은 제외합니다.',
    usageDetails: '사용량 집계 기준',
    usageHow:
      '진행 중이거나 중단된 요청도 실행 수에 포함됩니다. 토큰 수를 알 수 없는 요청은 미확인으로 표시하고 토큰 합계에서 제외합니다. 사내 설치 모델이 사용량을 보내지 않으면 서버가 토큰 수를 추정합니다. 추정치와 추정 여부를 알 수 없는 이전 기록도 합계에 포함합니다. 중단된 요청은 사용량이 일부만 기록될 수 있습니다. 실제 요금은 공급자에게 확인하십시오.',
    usageRefresh: '사용량 새로 고침',
    usageAsOf: (when: string) => `조회 시각 · ${when}`,
    usageNamesLoading: '이름을 확인하는 중입니다.',
    usageUsersFailed: '사용자 이름을 불러오지 못했습니다.',
    usageProjectsFailed: '프로젝트 이름을 불러오지 못했습니다.',
    usageNamesFailed: '사용자와 프로젝트 이름을 불러오지 못했습니다.',
    usageMissing: (number: string) => `이름 미확인 · 번호 ${number}`,
    usageMore: (name: string, n: number) => `${name} ${num(n)}건 모두 보기`,
    usageLess: (name: string) => `${name} 목록 접기`,
    usageLoading: '사용량을 불러오는 중…',
    usageFailed: '사용량을 불러오지 못했습니다.',
    usageInconsistent:
      '조회한 내역이 겹치거나 수치를 확인할 수 없어 사용량을 집계하지 않았습니다. 다시 시도하십시오.',
    usageEmpty: '아직 도우미를 사용한 기록이 없습니다.',
    usageTotal: (runs: number, tokens: number | null) =>
      tokens === null
        ? `실행 ${num(runs)}회 · 토큰 수 미확인`
        : `실행 ${num(runs)}회 · 토큰 ${num(tokens)}개`,
    usageByUser: '사용자별',
    usageByProject: '프로젝트별',
    usageColUser: '사용자',
    usageColProject: '프로젝트',
    usageColRuns: '실행',
    usageColTokens: '토큰',
    usageNoProject: '프로젝트 지정 없음',
    testTitle: '연결 시험',
    testLead:
      '저장된 키와 모델로 도구 없이 짧은 요청을 한 번 보내 공급자가 응답하는지 확인합니다. 토큰이 소량 사용됩니다.',
    testButton: '연결 시험',
    testing: '시험 중…',
    testDirty: '먼저 설정을 저장한 뒤 시험하십시오.',
    testOk: (model: string, answer: string, tokens: number | null) =>
      `연결되었습니다. 모델(${model})의 응답: "${answer}"${tokens === null ? '' : ` (토큰 ${num(tokens)}개)`}`,
    testNoKey: '키가 설정되어 있지 않아 시험하지 못했습니다.',
    testFail: '공급자와 통신하지 못했습니다. 키와 네트워크 설정을 확인하십시오.',
    perUser:
      '개인 구독 연결이 허용되고 사용자가 구독을 연결한 경우 해당 구독으로 요청합니다. 그 외에는 서버에 설정한 회사 API 키를 사용합니다. 요청 전에 도우미 위쪽에서 공급자를 확인하십시오.',
  },
} as const;
export const anomaly = {
  good: '양품',
  defect: '불량',
  goodRequired: '양품 · 필수',
  defectOptional: '불량 · 선택',
  lead: '양품 사진은 학습에 필요합니다. 불량 사진은 학습에 쓰지 않고 판정 기준 설정과 시험에만 사용합니다.',
  folderHint:
    '양품·불량 폴더를 함께 선택하면 자동으로 나눕니다. good·defect 또는 OK·NG도 인식합니다.',
  ready: '양품 사진으로 학습할 수 있습니다.',
  notReady: '학습과 기준 설정에 사용할 양품 사진을 추가하십시오.',
  evaluate: '사진마다 이상 점수를 계산하고 판정 기준을 정합니다.',
  trainGood: '학습용 양품',
  stagePhotos: (train: number, calibration: number) =>
    `학습용 양품 ${num(train)}장 · 기준 설정용 양품 ${num(calibration)}장`,
  calibrationGood: '기준 설정용 양품',
  testGood: '시험용 양품',
  plannedDefects: (n: number) =>
    n
      ? `불량 사진 ${num(n)}장은 학습에 쓰지 않고 기준 설정·시험에만 사용합니다.`
      : '양품만으로 학습할 수 있습니다. 놓친 불량이 있는지 확인하려면 불량 사진을 추가하십시오.',
  unassigned: (n: number) => `이름표가 없는 사진 ${num(n)}장은 제외합니다.`,
  group: '부품 묶음',
  groupHint:
    '같은 부품을 여러 번 찍은 사진에는 같은 이름을 입력하십시오. 비우고 저장하면 묶음이 해제됩니다.',
  saved: '저장했습니다.',
  saveFailed: '변경 내용을 저장하지 못했습니다.',

  /* ----- 결과 화면 ----- */
  eyebrowDone: '학습 완료',
  headline: (defects: number, caught: number) =>
    `시험 불량 ${num(defects)}장 중 ${num(caught)}장 검출`,
  headlinePartial: (defects: number, caught: number) =>
    `읽을 수 있는 시험 불량 ${num(defects)}장 중 ${num(caught)}장 검출`,
  /** 불량 시험이 0장. 양품 합격을 성적처럼 보이지 않고, 자동 합격 알약과 같은 말(불량 검증 없음)을 쓴다 */
  headlineUnverified: (good: number) => `불량 검증 없음 · 시험 양품 ${num(good)}장만 확인`,
  headlineNoTest: '시험 사진 없음',
  factMissedNone: (defects: number, partial = false) =>
    `${partial ? '읽을 수 있는 ' : ''}시험 불량 ${num(defects)}장의 이상 점수가 모두 기준 이상입니다.`,
  factMissed: (defects: number, missed: number, partial = false) =>
    `${partial ? '읽을 수 있는 ' : ''}시험 불량 ${num(defects)}장 중 ${num(missed)}장이 기준 미만입니다 (놓친 불량).`,
  factNoDefects: '시험 사진에 불량이 없어 불량을 놓치는지 확인하지 못했습니다.',
  factFlaggedNone: (good: number, partial = false) =>
    `${partial ? '읽을 수 있는 ' : ''}시험 양품 ${num(good)}장의 이상 점수가 모두 기준 미만입니다.`,
  factFlagged: (good: number, flagged: number, partial = false) =>
    `${partial ? '읽을 수 있는 ' : ''}시험 양품 ${num(good)}장 중 ${num(flagged)}장이 기준 이상입니다 (과검출).`,
  factFailures: (n: number) =>
    `점수를 계산하지 못한 ${num(n)}장은 위 집계에서 제외했습니다. 직접 확인하십시오.`,
  /** 시험 수로 말할 수 있는 것. 부품 단위 단측 95% 상한을 평이하게 */
  /** 사실만 말한다. 권하는 일은 자동 합격 블록의 주 단추 하나다 */
  missNone: '불량 부품 수와 놓친 부품 수로 놓침 비율의 상한을 확인할 수 없습니다.',
  factNoDefectScores: '시험 불량 사진의 점수를 계산하지 못해 불량을 놓치는지 확인하지 못했습니다.',
  noCalibrationDefect: '검증에 쓸 불량 점수가 없어 양품만으로 기준을 정했습니다.',
  missUnbounded: (parts: number) =>
    `시험한 불량 부품이 ${num(parts)}개뿐이어서, 이 결과로는 실제로 불량을 놓치는 비율에 대해 판단할 수 없습니다. 운영에 쓰기 전에 더 많은 불량 사진으로 확인하십시오.`,
  missCaught: (parts: number, upper: number) =>
    `시험한 불량 부품 ${num(parts)}개를 모두 찾았습니다. 시험한 부품 수를 고려한 놓침 비율의 95% 상한은 ${upper}%입니다. 실제 불량을 모두 찾는다는 뜻은 아닙니다.`,
  missMissed: (parts: number, missed: number, upper: number) =>
    `시험한 불량 부품 ${num(parts)}개 중 ${num(missed)}개를 놓쳤습니다. 시험한 부품 수를 고려한 놓침 비율의 95% 상한은 ${upper}%입니다.`,
  limitation:
    '이상 영역 표시는 양품과 다른 곳을 가리킬 뿐이며 불량의 종류나 크기를 판정하지 않습니다. 실제 불량인지는 원본 사진에서 확인하십시오.',
  retrainNote: '사진을 추가하거나 이름표를 바꾼 뒤에는 다시 학습해야 결과에 반영됩니다.',
  assessmentLead:
    '시험에서는 합격 후보 기준으로 검출 수를 셉니다. 실제 검사에서는 기준 이상이어도 재검할 수 있습니다.',
  assessmentCorner: '정답 \\ 이상 점수',
  below: '기준 미만',
  above: '기준 이상',
  matrixTest: '시험 사진',
  matrixCaption: (threshold: string, actual: number) =>
    `시험 사진, 기준 ${threshold}${Number(threshold) === actual ? '' : ' (반올림)'}`,
  matrixCorner: '정답 \\ 판정',
  matrixPass: '합격',
  matrixFail: '불합격',
  bigCaption: '시험 불량 검출',
  bigCaptionUnverified: '불량 검증 없음',
  /** 결과 화면 아래 접힘: 사진별 판정, 판정 기준, 새 사진 판정 */
  detailFold: '사진별 판정과 판정 기준',

  photosTitle: '확인할 사진',
  splitCounts: (test: number, val: number) => `(시험 ${num(test)}장 · 검증 ${num(val)}장)`,
  photosLead:
    '시험 사진과 검증 사진(판정 기준을 정하는 데 쓴 사진)입니다. 사진을 누르면 크게 보고 이상 영역을 겹쳐 볼 수 있습니다.',
  noPhotos: '확인할 시험·검증 사진이 없습니다.',
  groupTitle: {
    missed: '놓친 불량 (기준 미만인 불량)',
    falseAlarm: '과검출 (기준 이상인 양품)',
    failed: '점수를 계산하지 못한 사진',
    correct: '기준으로 구분한 결과가 정답과 일치하는 사진',
  },
  groupBody: {
    missed: '모델이 찾지 못해 합격 후보가 된 불량입니다. 가장 먼저 확인하십시오.',
    falseAlarm: '실제 검사에서는 재검이나 불합격이 될 수 있습니다.',
    failed: '원본 사진이 열리는지 확인하고 직접 판정하십시오.',
    correct: '',
  },
  splitTest: '시험',
  splitVal: '검증',
  truth: '정답',
  verdictLabel: '평가',
  scoreLine: (score: string, threshold: string) => `이상 점수 ${score} (기준 ${threshold})`,
  scoreEqual: '기준과 같음',
  scoreBelow: '반올림 전 기준 미만',
  scoreAbove: '반올림 전 기준 초과',
  thresholdExact: '반올림 전 판정 기준 보기',
  scoreMissing: '점수 없음 (처리 실패)',
  originalMissing: '원본 사진이 삭제되어 열 수 없습니다.',
  photoAria: (name: string) => `${name} 크게 보기`,
  shown: (shown: number, total: number) => `${num(total)}장 중 ${num(shown)}장 표시`,
  showAll: (n: number) => `모두 보기 (${num(n)}장)`,

  threshold: '판정 기준',
  thresholdLead:
    '이상 점수는 0~1 사이 값이며 양품 사진과 다를수록 큽니다. 점수가 기준 이상이면 불합격으로 판정합니다.',
  thresholdAuto: (t: string) => `현재 기준 ${t} · 학습 때 검증 사진으로 자동으로 정한 값`,
  thresholdManual: (t: string, auto: string) => `현재 기준 ${t} · 직접 정한 값 (자동 값 ${auto})`,
  band: (pass: string, fail: string | null) =>
    fail === null
      ? `합격 후보는 이상 점수 ${pass} 미만입니다. 자동 불합격 기준이 없어 그 외의 사진은 재검합니다.`
      : `이상 점수가 ${pass} 미만이면 합격 후보, ${fail} 이상이면 불합격 후보입니다. 그 사이는 재검합니다.`,
  equalBand: (pass: string) =>
    `이상 점수가 ${pass} 미만이면 합격 후보, 그 외에는 불합격 후보입니다.`,
  thresholdFrozen:
    '학습할 때 기준을 고정했습니다. 아래에서 기준 하나로 나눠 본 결과는 실제 판정에 반영되지 않습니다.',
  previewTitle: '기준 하나로 미리 보기',
  previewRisk: (missed: number) => `이 기준에서는 시험 불량 ${num(missed)}장을 놓칩니다.`,
  previewReset: '미리 보기 초기화',
  previewEdit:
    '합격 후보 기준을 바꾸면 재검 범위도 달라집니다. 아래는 기준 하나로 나눠 본 시험 결과입니다.',
  thresholdInput: '판정 기준 값',
  stripGood: '양품',
  stripDefect: '불량',
  stripLegend: '채운 점: 시험 사진 · 빈 점: 검증 사진 · 세로선: 판정 기준',
  stripRange: (min: number, max: number) => `막대 범위 ${min}~${max}`,
  outsideRange: '입력한 기준이 막대 범위를 벗어났습니다. 미리 보기에는 입력한 값을 씁니다.',
  noTestDefects: '시험 불량 점수가 없어 놓친 불량 수는 알 수 없습니다.',
  noTestGood: '시험 양품 점수가 없어 과검출 수는 알 수 없습니다.',
  aboveCount: (label: string, total: number, above: number) =>
    `시험 ${label} ${num(total)}장 중 ${num(above)}장이 기준 이상입니다.`,
  previewNoTest: '시험 사진이 없어 미리 볼 수 없습니다.',
  apply: '기준 적용',
  applying: '적용하는 중…',
  applied: '판정 기준을 적용했습니다.',
  resetAuto: (t: string | null) => `자동 값으로 되돌리기${t === null ? '' : `(${t})`}`,
  thresholdLine: (t: number) => `판정 기준 ${t}`,
  outOfRange: '0 이상 1 이하의 값을 입력하십시오.',

  suspended: '자동 합격 보류 중',
  suspendedBody: (reason: string) =>
    `${reason} 그래서 점수가 기준보다 낮은 사진도 합격 대신 재검으로 판정합니다.`,
  overridden: '자동 합격 허용 중',
  overriddenBody: (reason: string) =>
    `${reason} 그런데도 점수가 기준보다 낮은 사진을 합격으로 판정하도록 허용되어 있습니다.`,
  reasons: {
    insufficient_good_score_variation: '양품의 이상 점수 분포를 확인할 수 없습니다.',
    calibration_processing_failed: '검증 사진 중에 점수를 계산하지 못한 사진이 있습니다.',
    miss_bound_exceeded: '확인한 불량이 아직 적어 놓치는 비율이 목표 안에 든다고 말할 수 없습니다.',
    independent_defect_missed: '시험에서 놓친 불량이 있습니다.',
    no_independent_defect_check: '시험에 점수를 계산한 불량 사진이 없습니다.',
    calibration_defect_missed: '검증 사진에서 놓친 불량이 있습니다.',
    model_evidence_unavailable: '모델의 평가 기록을 읽을 수 없습니다.',
  },
  enable: '자동 합격 허용',
  disable: '허용 해제',
  confirmTitle: '자동 합격을 허용하시겠습니까?',
  confirm: '허용',
  confirmation: (reason: string, threshold: string) =>
    `${reason} 허용하면 점수가 기준 ${threshold}보다 낮은 사진은 사람의 확인 없이 합격으로 판정되므로 불량이 통과할 수 있습니다. 허용한 계정과 시각이 기록됩니다.`,
  /** at: 화면 공통 형식으로 바꾼 시각 (formatUnix) */
  recorded: (actor: string, at: string) => `${actor} 계정이 ${at}에 허용했습니다.`,

  heatmap: '이상 영역 표시',
  opacity: '표시 진하기',
  heatmapHint: '파랑·청록: 기준 아래의 작은 차이 · 주황·빨강: 기준 이상의 차이',
  heatmapFailed: '이상 영역 이미지를 불러오지 못했습니다.',

  judgeOk: (score: string, threshold: string) =>
    `이상 점수 ${score} · 기준 ${threshold} 미만이므로 합격으로 판정했습니다.`,
  judgeNg: (score: string, threshold: string) =>
    `이상 점수 ${score} · 기준 ${threshold} 이상이므로 불합격으로 판정했습니다.`,
  judgeReview: (score: string, threshold: string) =>
    `이상 점수 ${score} · 기준 ${threshold} 미만이지만 자동 합격이 보류되어 재검으로 판정했습니다.`,
  judgeBetween: (score: string, pass: string, fail: string) =>
    `이상 점수 ${score} · 재검 구간입니다 (합격 후보는 ${pass} 미만, 불합격 후보는 ${fail} 이상).`,
  judgeNoReject: (score: string, pass: string) =>
    `이상 점수 ${score} · 합격 후보 기준 ${pass} 이상이며 자동 불합격 기준이 없어 재검합니다.`,
  judgeRounded: '표시값은 반올림했습니다. 판정에는 반올림하기 전의 값을 사용합니다.',
  judgeNoThreshold: '모델의 평가 기록을 읽을 수 없어 재검으로 판정했습니다.',
  processingFailed: '사진을 처리하지 못해 재검으로 판정했습니다. 원본을 직접 확인하십시오.',
  regions: (n: number) =>
    n === 0 ? '기준 이상의 영역이 없습니다.' : `기준 이상의 영역 ${num(n)}곳`,

  approvalPhotos: (n: number) => `프로젝트 사진 ${num(n)}장`,
  approvalModels: (n: number) => `프로젝트 모델 ${num(n)}개`,
  assistantReadiness: (
    total: number,
    train: number | null,
    calibration: number | null,
    defects: number | null,
  ) =>
    [
      `사진 ${num(total)}장`,
      train === null ? null : `학습용 양품 ${num(train)}장`,
      calibration === null ? null : `기준 설정용 양품 ${num(calibration)}장`,
      defects === null ? null : `불량 ${num(defects)}장`,
    ]
      .filter(Boolean)
      .join(' · '),
  verdict: { OK: '합격', NG: '불합격', REVIEW: '재검' },
};

/** 영역 분할: 사진과 이름표(마스크 편집) */
export const segmentation = {
  exportTitle: '이름표 내보내기',
  exportPng: '마스크 PNG',
  exportLabelMe: 'LabelMe JSON',
  exporting: '내려받는 중…',
  exportNote:
    '이 사진의 서버에 저장된 마스크를 원본 좌표로 내려받습니다. PNG의 픽셀 0은 배경이고 n은 불량 종류 순서의 n번째입니다.',
  exportClasses: (names: string) =>
    `PNG를 다시 가져올 때는 불량 종류 순서(${names})를 함께 보관하십시오.`,
  exportLabelMeNote:
    'LabelMe의 imagePath는 서버에 기록된 사진 파일 이름입니다. 함께 보관하는 사진의 파일 이름과 맞춰 두십시오.',
  exportUnreviewed:
    '확인하지 않은 사진은 내보낼 수 없습니다. 마스크를 저장하거나 불량 없음으로 확인한 뒤 내려받으십시오.',
  exportDirty: '저장하지 않은 획은 내보내지 않습니다. 저장한 뒤 내려받으십시오.',
  exportDone: (name: string) => `${name} 파일 내려받기를 시작했습니다.`,
  exportFailed: '이름표를 내려받지 못했습니다.',
  lead: "사진을 올린 뒤 사진마다 불량이 있는 영역을 칠하십시오. 불량이 없는 사진은 '불량 없음으로 저장'을 누릅니다. 학습하려면 사진을 10장 이상 확인하고 그중 한 장 이상에 불량 영역을 칠해야 합니다.",
  emptyTitle: '사진 폴더를 여기에 끌어다 놓으십시오',
  emptyBody: '양품만 든 폴더는 미리 보기에서 전체를 양품으로 지정할 수 있습니다.',
  tree: ['부품_사진/', '├ IMG_0001.png', '├ IMG_0001.json', '└ …'],
  treeLabel: '폴더 예시',
  addPhotos: '사진 더 넣기',
  importNote:
    'LabelMe JSON은 사진과 같은 폴더에 같은 이름으로 넣고 미리보기에서 짝을 확인하십시오.',
  photoList: '사진 목록',
  reviewedAria: ' (확인함)',
  stageAria: (name: string) => `${name} 마스크 편집 영역`,
  toolsLabel: '도구',
  tools: {
    brush: '브러시',
    erase: '지우개',
    polygon: '다각형',
    rectangle: '사각형',
    pan: '화면 이동',
  },
  brushSize: '브러시 크기',
  px: (n: number) => `${n}px`,
  undo: '되돌리기',
  redo: '다시 실행',
  zoomIn: '확대',
  zoomOut: '축소',
  zoomFit: '맞춤',
  zoomValue: (pct: number) => `${pct}%`,
  showMask: '마스크 표시',
  maskHidden: '마스크와 초안을 숨겼습니다. 마스크 표시를 켠 뒤 편집하십시오.',
  hiddenSave:
    '저장하지 않은 획이 있습니다. 마스크 표시를 켜고 변경 사항을 확인한 뒤 사진을 옮기십시오.',
  maskOpacity: '진하기',
  classPick: '불량 종류',
  classGroup: '그릴 불량 종류',
  classNone: '불량 종류가 없습니다. 종류를 먼저 추가하십시오.',
  classKey: (n: number, name: string) => `${name} (${n}번 키)`,
  save: '저장',
  saving: '저장하는 중…',
  saved: '저장했습니다.',
  saveNext: '저장하고 다음 사진',
  noDefect: '불량 없음으로 저장',
  unsaved: '저장하지 않은 변경이 있습니다.',
  unsavedMove: '사진을 옮기면 변경을 저장합니다.',
  unsavedNext: '저장하지 않은 변경이 있습니다. 다음 단계로 가면 먼저 저장합니다.',
  unknownNext:
    '마스크 저장 여부를 확인하지 못했습니다. ‘다시 저장’을 누른 뒤 다음 단계로 이동하십시오.',
  unknownStepNext:
    '마스크 저장 여부를 확인하지 못했습니다. ‘다시 불러오기’를 눌러 확인한 뒤 다음 단계로 이동하십시오.',
  reviewedYes: '확인함',
  reviewedNo: '아직 확인하지 않음',
  /** 저장 전 획이 있을 때의 확인 상태 (저장된 상태라는 뜻) */
  previousState: (state: string) => `이전 저장 상태: ${state}`,
  paintedClasses: (names: string) => `칠한 종류: ${names}`,
  nothingPainted: '칠한 영역이 없습니다.',
  help: [
    'B 브러시 · E 지우개 · P 다각형 · R 사각형 · H 화면 이동',
    '1~9 불량 종류 · [ ] 브러시 크기 · + − 0 확대·축소·맞춤',
    'Ctrl+Z 되돌리기 · Ctrl+Shift+Z 다시 실행 · Ctrl+S 저장',
    '방향키로 십자 표시를 옮기고 Space로 찍습니다. 다각형은 Enter로 닫고 Esc로 취소합니다.',
    'PageUp·PageDown 이전·다음 사진',
  ],
  polygonHint: '꼭짓점을 차례로 누르십시오. 첫 점을 누르거나 Enter를 누르면 닫습니다.',
  rectangleHint: '마주 보는 두 꼭짓점을 누르거나 끌어서 그리십시오.',
  keyboardSummary: '키보드 사용법',
  position: (x: number, y: number) => `십자 표시 위치 ${x}, ${y}`,
  strokeCount: (n: number) => `저장 전 ${n}획`,
  /** 보낸 획의 답을 잃었다. 그 뒤에 더 그린 획이 있을 수 있으므로 모두 저장 전일 수도 있다고만 한다. */
  strokesUnknown: (n: number) => `저장 여부 미확인 · 저장 전 ${n}획일 수 있음`,
  conflict:
    '다른 곳에서 이 사진의 마스크를 먼저 수정했습니다. 최신 마스크를 다시 불러왔습니다. 저장하지 못한 획은 ‘획 복원’으로 되살릴 수 있습니다.',
  refusedReload:
    '이번 변경은 저장되지 않았습니다. 최신 마스크를 불러오지 못했습니다. 다른 변경의 저장 여부를 확인하려면 다시 불러오십시오.',
  /** 내 저장이 끝난 뒤, 그 답이 오기 전에 다른 사람이 바꿨다 */
  overtaken:
    '저장한 뒤 다른 곳에서 이 사진의 마스크를 수정했습니다. 최신 마스크를 불러왔습니다. 그린 획은 ‘획 복원’으로 되살릴 수 있습니다. 사진을 보고 다시 확인하십시오.',
  reloadFailed:
    '최신 마스크를 불러오지 못했습니다. 앞선 저장은 아직 확인되지 않았습니다. 저장 여부를 확인하려면 다시 불러오십시오.',
  unknown: '마스크 저장 여부를 확인하지 못했습니다. ‘다시 저장’을 누르십시오.',
  /** 되돌리기·다시 실행의 저장 */
  unknownStep: '마스크 저장 여부를 확인하지 못했습니다. ‘다시 불러오기’를 눌러 확인하십시오.',
  /** 앞의 저장은 답을 잃었고, 나중에 보낸 저장만 거절되었다 */
  refusedUnknown: (reason: string) =>
    `나중에 보낸 저장은 거절되었습니다. ${reason} 앞서 보낸 마스크가 저장되었는지는 확인하지 못했습니다. ‘다시 불러오기’를 눌러 확인하십시오.`,
  /** 답을 잃었던 앞의 저장이 서버에 있다 */
  storedThenRefused: (reason: string) =>
    `앞서 보낸 마스크는 저장되었습니다. 나중에 보낸 변경은 저장하지 못했습니다. ${reason}`,
  storedBefore:
    '앞서 보낸 마스크가 저장되어 있어 그 마스크를 표시합니다. 나중에 그린 획은 ‘획 복원’으로 되살릴 수 있습니다.',
  storedShown: '앞서 보낸 마스크가 저장되어 있어 그 마스크를 표시합니다.',
  notStored: '앞서 보낸 마스크가 서버에 저장되지 않은 것을 확인했습니다.',
  retrySave: '다시 저장',
  reloaded: '최신 마스크를 다시 불러왔습니다. 칠한 영역을 확인하십시오.',
  retryLoad: '다시 불러오기',
  maskLoading: '마스크를 불러오는 중…',
  maskFailed: '마스크를 불러오지 못했습니다.',
  maskChanged: '다른 곳에서 마스크를 수정했습니다.',
  maskRetry: '마스크 다시 불러오기',
  saveFailed: '저장하지 못했습니다.',
  tooManyStrokes: '한 번에 저장할 수 있는 획은 10,000개입니다. 먼저 저장하십시오.',
  reviewedCount: (done: number, total: number) => `확인한 사진 ${num(done)} / ${num(total)}장`,
  ready: (n: number) => `확인한 사진 ${num(n)}장 · 학습할 수 있습니다.`,
  fewer: (cls: string, n: number) =>
    `'${cls}'${particle(cls, '을/를')} 칠한 확인 사진이 ${num(n)}장뿐입니다. 15장 이상이면 더 안정적으로 찾습니다.`,
  prev: '이전 사진',
  next: '다음 사진',
  perClassCount: (cls: string, n: number) => `${cls} ${num(n)}장`,
} as const;

/** 영역 분할: 결과 확인(결과) */
export const segResult = {
  /** 큰 숫자 앞의 말 */
  found: '찾음',
  passed: '합격 후보',
  eyebrowDone: '학습 완료',
  headline: (defects: number, found: number) =>
    `시험 불량 ${num(defects)}장 중 ${num(found)}장 검출`,
  headlineNoDefects: (good: number) => `시험 사진 ${num(good)}장 중 불량이 없습니다`,
  headlineNoTest: '따로 둔 시험 사진이 없습니다',
  validationOnlyTitle: (n: number) => `검증 사진 ${num(n)}장이 모두 양품입니다`,
  validationOnlyLine: (n: number, rejected: number, review: number) =>
    `검증 양품 ${num(n)}장 중 과검출 ${num(rejected)}장, 재검 ${num(review)}장입니다.`,
  validationOnlyNote:
    '실제 불량 사진이 없어 놓친 불량을 확인할 수 없습니다. 불량 사진을 추가하고 불량 영역을 칠한 뒤 다시 학습하십시오.',
  validationOvercalls: (n: number) => `과검출 ${num(n)}장`,
  validationOvercallScope: (n: number) => `검증 양품 ${num(n)}장 중 불합격으로 판정한 수입니다.`,
  validationNoReal: '평가 사진에 불량이 없어 놓치는지 확인하지 못했습니다.',
  regionMatch: (percent: number) =>
    `정답과 예측 영역을 합친 넓이 중 겹치는 부분이 ${num(percent)}% 이상이면 불량 영역을 찾은 것으로 셉니다.`,
  headlineValidation: (defects: number, found: number) =>
    `검증 불량 ${num(defects)}장 중 ${num(found)}장에서 불량 영역을 찾았습니다`,
  factValidation: (defects: number, found: number) =>
    `검증 불량 사진 ${num(defects)}장 중 ${num(found)}장에서 실제 불량 영역을 찾았습니다.`,
  validationNote:
    '검증 사진은 모델을 고를 때 썼습니다. 현장 근거는 운영 모델을 지정한 뒤 쌓입니다. 비운영 검사는 제외합니다.',
  bigCaptionValidation: '불량 위치를 하나 이상 찾은 검증 사진',
  factMissed: (n: number, missed: number) =>
    `시험 불량 ${num(n)}장 중 ${num(missed)}장은 판정 기준으로는 합격입니다 (놓친 불량).`,
  factMissedNone: (n: number) =>
    `시험 불량 ${num(n)}장을 모두 불합격 또는 재검 기준으로 찾았습니다.`,
  factHeld: (n: number) =>
    `놓친 불량 중 ${num(n)}장은 자동 합격 보류로 재검이 되었습니다. 보류하지 않았다면 합격으로 나갈 사진입니다.`,
  factFlagged: (good: number, flagged: number) =>
    `시험 양품 ${num(good)}장 중 ${num(flagged)}장을 불합격으로 판정했습니다 (과검출).`,
  factFlaggedNone: (good: number) => `시험 양품 ${num(good)}장을 불합격으로 판정하지 않았습니다.`,
  factReview: (n: number) => `재검으로 판정한 시험 사진이 ${num(n)}장 있습니다.`,
  limitation:
    '판정은 모델이 불량으로 분류한 연결 영역의 최대 확률로 합니다. 영역을 놓친 사진은 합격이 되기 쉬우므로 놓친 불량을 가장 먼저 확인하십시오.',
  staleNote:
    '학습 뒤에 사진이나 마스크가 바뀌었습니다. 아래 숫자는 학습할 때의 사진 기준이며, 보이는 정답 마스크는 지금의 마스크입니다. 다시 학습하면 새 기준으로 계산합니다.',
  retrainNote:
    '사진이나 마스크를 고치면 다시 학습해야 결과에 반영됩니다. 기준을 바꾸면 모델의 기존 점수로 판정을 다시 계산합니다.',
  bigCaption: '시험 불량 검출',
  bigCaptionGood: '시험 양품 합격',
  matrixCaption: (pct: string) => `시험 사진 · 판정 기준 ${pct}`,
  matrixCorner: '정답 \\ 판정',
  matrixPass: '합격',
  matrixReview: '재검',
  matrixFail: '불합격',
  good: '양품',
  defect: '불량',
  classTitle: '불량 종류별 결과',
  classLead: '따로 둔 시험 사진 기준입니다. 영역 단위로 찾은 수와 픽셀 겹침(IoU)을 보입니다.',
  classCaption: '불량 종류별 따로 둔 시험 결과',
  classLeadValidation: '모델을 고를 때 사용한 검증 사진의 영역 수와 픽셀 겹침입니다.',
  classCaptionValidation: '불량 종류별 검증 결과',
  colClass: '종류',
  colFound: '찾음',
  colMissed: '놓침',
  colFalse: '잘못 표시',
  colIoU: '픽셀 겹침',
  iouNone: '–',
  iouHelp:
    '픽셀 겹침(IoU)은 칠한 영역과 모델 영역이 겹치는 정도입니다. 1에 가까울수록 모양이 같습니다.',
  suspended: '자동 합격 보류 중',
  suspendedReasons: {
    noValidationDefects:
      '검증 사진에 불량이 없어 합격으로 판정해도 되는지 확인하지 못했습니다. 합격이 될 사진은 모두 재검으로 판정합니다.',
    validationMissed: (n: number) =>
      `검증 불량 ${num(n)}장이 판정 기준 아래의 점수여서 기준이 불량을 놓칠 수 있습니다. 합격이 될 사진은 모두 재검으로 판정합니다.`,
    independentMissed:
      '따로 둔 시험의 불량 중 판정 기준으로는 합격인 사진이 있습니다. 합격이 될 사진은 모두 재검으로 판정합니다.',
  },
  suspendedHow: '이 상태는 서버가 판정한 것이며 화면에서 해제할 수 없습니다.',
  automaticPassOk: (n: number) =>
    `검증 불량은 ${num(n)}장이며 현재 서버 판정 기준에서 자동 합격을 허용합니다.`,
  zeroMiss: (pct: number) =>
    `검증 불량을 모두 찾았지만, 실제로 놓치는 비율은 최대 ${pct}%까지일 수 있습니다(95% 신뢰). 따로 둔 시험으로 확인하십시오.`,
  /** 결과 화면 아래 접힘: 종류별 표, 사진별 판정, 판정 기준, 새 사진 판정 */
  detailFold: '종류별 표, 사진별 판정과 판정 기준',
  photosTitle: (test: number, validation: number) =>
    test && validation ? '평가 사진' : test ? '시험 사진' : validation ? '검증 사진' : '평가 사진',
  photosBySplit: (test: number, validation: number) =>
    `${num(test + validation)}장 (시험 ${num(test)}장 · 검증 ${num(validation)}장)`,
  photosLead:
    '놓친 불량, 재검, 과검출 순서로 보입니다. 사진을 누르면 정답 영역과 모델의 놓친·잘못 표시한 영역을 겹쳐 볼 수 있습니다.',
  noPhotos: '결과에 표시할 시험·검증 사진이 없습니다.',
  shown: (shown: number, total: number) => `${num(total)}장 중 ${num(shown)}장 표시`,
  showAll: (n: number) => `모두 보기 (${num(n)}장)`,
  groupTitle: {
    missed: '놓친 불량 (판정 기준으로는 합격인 불량)',
    review: '재검 (사람이 확인해야 함)',
    falseAlarm: '과검출 (양품을 불합격으로 판정)',
    missedRegions: '영역을 놓친 사진 (불합격·재검이지만 정답 영역을 못 찾음)',
    correct: '맞게 판정한 사진',
  },
  groupBody: {
    missed: '모델이 찾지 못해 합격 후보가 된 불량입니다. 가장 먼저 확인하십시오.',
    review: '',
    falseAlarm: '양품을 버리거나 다시 검사하게 되는 오류입니다.',
    missedRegions: '불량 사진은 잡았지만 칠해 둔 영역 중 일부를 모델이 찾지 못했습니다.',
    correct: '',
  },
  photoAria: (name: string) => `${name} 크게 보기`,
  splitTest: '시험',
  splitVal: '검증',
  truthDefect: '정답 불량',
  truthGood: '정답 양품',
  verdictLine: (verdict: string) => `판정 ${verdict}`,
  verdictHeld: (raw: string, shown: string) => `기준으로는 ${raw}, 자동 합격 보류로 ${shown}`,
  scoreLine: (pct: string) => `영역 확률 ${pct}`,
  scoreNoRegion: '모델이 찾은 영역 없음',
  scoreUnknown: '영역 확률 미기록',
  noRegion: '모델이 찾은 영역이 없습니다.',
  regionCounts: (missed: number, wrong: number) =>
    `놓친 영역 ${num(missed)}곳 · 잘못 표시한 영역 ${num(wrong)}곳`,
  legendTruth: '정답 영역 (칠한 마스크)',
  currentMask: '현재 편집 중인 마스크',
  currentMaskHint:
    '학습 당시의 사진과 마스크가 보관되지 않았습니다. 현재 사진과 마스크는 평가할 때와 다를 수 있습니다.',
  classColors: '불량 종류별 원래 색',
  classHint:
    '원래 색으로 보려면 정답과 예측을 하나씩 켜서 비교하십시오. 두 마스크의 종류별 색은 서로 다를 수 있습니다.',
  maskRetry: '마스크 다시 불러오기',
  truthLoading: '정답 마스크를 불러오는 중…',
  predictionLoading: '예측 마스크를 불러오는 중…',
  predictionFailed: '예측 마스크를 불러오지 못했습니다.',
  truthUnavailable: '이 사진의 정답 마스크가 보관되지 않았습니다.',
  legendMissed: '놓친 영역',
  legendFalse: '잘못 표시한 영역',
  legendPredictedMask: '모델이 찾은 영역 (예측 마스크)',
  legendFound: '정답에 맞은 영역 (박스)',
  originalOnly: '원본만 보기',
  overlaysAll: '겹침 모두 켜기',
  predictionMissing:
    '이 사진에는 모델이 찾은 마스크가 저장되어 있지 않습니다(이전에 학습한 모델). 놓친·잘못 표시한 영역의 박스만 볼 수 있으며, 다시 학습하면 마스크도 보입니다.',
  legendPredicted: '모델이 찾은 영역',
  opacity: '진하기',
  masksHidden:
    '정답과 예측 마스크를 모두 껐습니다. 두 마스크를 비교하려면 ‘겹침 모두 켜기’를 누르십시오.',
  emptyMasks: '정답과 예측 마스크 모두 표시된 불량 영역이 없습니다.',
  truthOnly: '정답 마스크만 켰습니다. 모델이 찾은 영역과 비교하려면 예측 마스크를 켜십시오.',
  predictionOnly: '예측 마스크만 켰습니다. 정답과 비교하려면 정답 영역을 켜십시오.',
  overlayHint:
    '하늘색 면은 정답, 자주색 빗금은 예측입니다. 두 표시가 겹치지 않은 부분을 확인하십시오.',
  maskMissing: '정답 마스크를 불러오지 못했습니다.',
  policyTitle: '판정 기준',
  policyLead:
    '모델이 찾은 영역의 최대 확률로 판정합니다. 이 기준은 이 프로젝트의 모든 검사에 쓰입니다.',
  policyBar: (ng: string, review: string, pass = review) =>
    ng === review
      ? `${ng} 이상은 불합격, ${ng} 미만은 합격 후보입니다.`
      : `${ng} 이상은 불합격, ${review} 이상 ${ng} 미만은 재검, ${pass} 미만은 합격 후보입니다.`,
  policyHeld: '자동 합격 보류 중이거나 비운영 검사이면 합격 후보도 재검합니다.',
  policyAria: '불합격 기준 (영역 확률)',
  policyValue: '불합격 기준',
  policySave: '기준 저장',
  policyConfirm: '불합격 기준을 변경하시겠습니까?',
  policyChange: (before: string, after: string, wider: boolean) =>
    `불합격 기준이 ${before}에서 ${after}로 바뀝니다.${wider ? ' 합격 후보 범위가 넓어져 불량을 놓칠 수 있습니다.' : ''}`,
  policyAccept: '변경한 기준 저장',
  policySaved: '판정 기준을 저장했습니다.',
  policySaveFailed: '판정 기준을 저장하지 못했습니다.',
  policyPreview: (
    split: 'test' | 'val',
    defects: number,
    missed: number,
    good: number,
    flagged: number,
  ) => {
    const risk = defects
      ? `불량 ${num(defects)}장 중 ${num(missed)}장이 합격 후보입니다.`
      : '불량이 없어 놓친 불량을 확인할 수 없습니다.';
    const loss = good
      ? `양품 ${num(good)}장 중 ${num(flagged)}장이 불합격입니다.`
      : '양품이 없어 과검출을 확인할 수 없습니다.';
    return `이 기준을 ${split === 'test' ? '시험' : '검증'} 사진에 적용하면 다음과 같습니다. ${risk} ${loss}`;
  },
  policyRisk: '놓칠 수 있는 불량이 있습니다. 합격 후보가 된 불량 사진을 확인하십시오.',
  policyPreviewNone: '시험·검증 사진이 없어 미리 볼 수 없습니다.',
  tester: '단일 사진 판정',
  testerDrop: '사진을 여기에 끌어다 놓으십시오',
  testerNote:
    '모델이 찾은 영역을 사진에 표시합니다. 사진과 판정은 학습 자료나 검사 기록에 추가되지 않습니다.',
  testerPick: '사진 선택',
  judging: '판정 중…',
  judgeFailed: '판정하지 못했습니다. 다시 시도하십시오.',
  judgedPhoto: '판정한 사진',
  judgeRegions: (n: number) => `모델이 찾은 영역 ${num(n)}곳`,
  judgeNone: '모델이 찾은 영역이 없습니다.',
  regionList: '모델이 찾은 영역별 확률과 면적',
  regionGuide:
    '각 영역에서 가장 높은 픽셀 확률을 표시합니다. 그중 가장 큰 값으로 판정합니다. 영역을 누르면 위치를 파란 선으로 표시합니다.',
  regionRange: (first: number, last: number, total: number) =>
    `${num(first)}–${num(last)} / ${num(total)}곳`,
  previousRegions: '이전 영역',
  nextRegions: '다음 영역',
  judgeRegion: (cls: string, confidence: number | undefined, area: number) =>
    `${cls} · 영역 확률 ${confidence == null ? '미측정' : scorePercentText(confidence)} · ${num(area)}픽셀`,
  predictedOverlay: '모델이 찾은 영역 표시',
  emptyOverlay: '표시할 영역이 없어 원본과 같습니다.',
  exportNone: '영역 분할 모델의 패키지 내보내기는 아직 제공하지 않습니다.',
} as const;

/** 운영 준비 안내(결과 화면 아래) */
export const apply = {
  title: '운영 준비',
  readyLead:
    '폴더의 사진을 한꺼번에 검사하거나, 모델을 독립 실행 패키지로 내려받아 다른 환경에서 쓸 수 있습니다.',
  startInspection: '폴더 검사 시작',
  openPackage: '모델 패키지',
  noModelLead: '학습을 마친 모델이 있어야 운영에 쓸 수 있습니다.',
} as const;

/** 폴더 검사 */
export const inspection = {
  back: '운영 현황',
  backToRuns: '검사 목록',
  eyebrow: (name: string) => `${name} · 운영`,
  title: '폴더 검사',
  loadFailed: '검사 화면을 불러오지 못했습니다.',
  toTrain: '학습으로 이동',
  stepModel: '운영 모델',
  stepTrialModel: '비운영 검사 모델',
  modelLatest: '가장 최근에 학습한 모델',
  /** 검사 시작 첫 카드: 결과 화면의 판단 한 줄. 검사 금지 둘은 시작 단추를 막는 이유이기도 하다 */
  gate: {
    recall:
      '검증에서 불량 위치를 충분히 찾지 못한 모델이라 검사를 시작할 수 없습니다. 결과 화면의 다음 할 일대로 다시 학습하십시오.',
    pretrainedFile: inspectionNeedsPretrained,
    held: '자동 합격 보류 중이므로 모델이 합격으로 본 사진도 사람이 확인합니다.',
    storedMet: '저장 평가 기준은 충족했습니다.',
    storedHeld:
      '저장 평가 기준은 충족했습니다. 자동 합격은 보류 중이므로 합격 후보도 사람이 확인합니다.',
  },
  /** 검사 금지인 모델의 시작 단추 옆 */
  gateBlocked: '이 모델로는 검사를 시작할 수 없습니다. 위의 이유를 확인하십시오.',
  gateChecking: '이 모델로 검사할 수 있는지 확인하고 있습니다.',
  gateUnavailable: '모델 결과를 불러오지 못했습니다. 검사 가능 여부를 다시 확인하십시오.',
  currentInspectionModel: (name: string, trial: boolean) =>
    `${trial ? '비운영 검사 모델' : '운영 모델'} · ${name}`,
  gateRetry: '검사 가능 여부 다시 확인',
  gateBlockedTag: '검사 시작 불가',
  gateCheckingTag: '검사 가능 여부 확인 중',
  outputRemoved: (name: string) =>
    `선택한 복사 폴더 ‘${name}’의 등록 정보가 바뀌었습니다. 복사할 곳을 다시 선택하십시오.`,
  outputReset: '복사하지 않음으로 변경',
  outputAgain: '복사할 폴더를 다시 선택하십시오.',
  modelOnly: (id: string) => `모델 ${id}`,
  stepInput: '검사할 사진',
  sourceGroup: '사진을 가져올 곳',
  sourceFolder: '서버 폴더',
  sourceUpload: '내 컴퓨터의 사진',
  folderLabel: '서버에 등록된 입력 폴더',
  folderNote:
    '관리자가 등록한 폴더를 하위 폴더까지 한 번 검사합니다. 바로 가기와 심볼릭 링크는 건너뜁니다.',
  folderOnce:
    '한 번에 사진 5,000장, 합계 4 GiB 이하로 폴더를 나누십시오. 모든 사진을 저장한 뒤 시작하십시오.',
  folderReading: '하위 폴더까지 사진을 접수하고 있습니다. 접수를 마치면 장수를 표시합니다.',
  folderFailed: '사진을 접수하지 못해 판정 결과가 없습니다.',
  folderCheck: '입력 폴더와 읽기 권한, 사진 수와 용량을 확인한 뒤 다시 검사하십시오.',
  folderAgain: '입력 폴더를 다시 선택하십시오.',
  folderRemoved: (name: string) =>
    `선택한 ‘${name}’ 폴더의 등록 정보가 바뀌었습니다. 폴더를 다시 선택하십시오.`,
  folderRegister: '관리에서 폴더 등록',
  folderNone:
    '등록된 입력 폴더가 없습니다. 관리자에게 서버 폴더 등록을 요청하거나 사진을 올려서 검사하십시오.',
  folderPick: '폴더 선택',
  uploadDrop: '검사할 사진을 여기에 끌어다 놓으십시오',
  uploadNote:
    '한 번에 최대 5,000장, 4 GiB까지 검사할 수 있습니다. 사진은 서버에 저장되어 결과 화면에서 다시 볼 수 있습니다.',
  uploadPick: '사진 선택',
  uploadFolder: '폴더 선택',
  uploadChosen: (n: number) => `사진 ${num(n)}장을 선택했습니다.`,
  uploadSource: (name: string, folder: boolean, others: number) =>
    `${folder ? '폴더' : '파일'} ‘${name}’${others ? ` 외 ${num(others)}개` : ''}`,
  uploadReading: '검사할 사진을 확인하는 중…',
  uploadSkipped: (n: number) => `지원하지 않는 형식의 파일 ${num(n)}개는 제외했습니다.`,
  uploadEmpty: `검사할 수 있는 사진이 없습니다. ${photoFormats} 형식의 사진을 선택하십시오.`,
  uploadUnreadable: upload.unreadableFolder,
  uploadLimit: '한 번에 5,000장과 4 GiB를 넘지 않도록 나누어 선택하십시오.',
  uploadClear: '선택 해제',
  start: '검사 시작',
  starting: '검사를 시작하는 중…',
  startFailed: '검사를 시작하지 못했습니다.',
  folderNotFound:
    '서버에 등록된 폴더를 찾을 수 없습니다. 폴더가 지워졌거나 등록이 바뀌었을 수 있으니 목록을 다시 불러오십시오.',
  reloadFolders: '폴더 목록 다시 불러오기',
  unreadableRun: (id: string) =>
    `지금 읽을 수 없는 검사 · 번호 ${id} · 담당자에게 검사 파일 확인을 요청하십시오.`,
  runsTitle: '검사 기록',
  runsEmpty: '아직 검사한 기록이 없습니다.',
  runsEmptyAvailable: '보관 전이나 보관함에 표시할 검사가 없습니다.',
  runsUnlinked: '이 설치에서 열 수 있는 검사 기록이 없습니다.',
  runsEmptyFiltered: '이 조건에 맞는 검사 기록이 없습니다.',
  archiveFilterLabel: '검사 기록 보기',
  archiveFilter: {
    available: '전체',
    active: '보관 전',
    archived: '보관함',
    deleted: '삭제 기록',
  } as Record<string, string>,
  deletedOnly: '삭제한 검사는 기록만 남습니다. 사진을 열거나 판정을 바꿀 수 없습니다.',
  archivedTag: '보관함',
  deletedTag: '삭제됨',
  archivedAt: (at: string) => `${at}에 보관`,
  deletedAt: (at: string) => `${at}에 삭제`,
  runsFailed: '검사 기록을 불러오지 못했습니다.',
  runName: (id: string) => `검사 ${id}`,
  runOpen: '열기',
  runProgress: (done: number, total: number) => `${num(done)} / ${num(total)}장`,
  /** 사람이 아직 확정하지 않은 재검(처리하지 못한 사진 포함). 자동 불합격은 세지 않는다 */
  needsAttention: (n: number) => `확인 대기 ${num(n)}장`,
  atDeletion: (state: string) => `삭제 당시 ${state}`,
  /** 삭제한 검사에는 확인할 일이 남아 있지 않다. 지금 남은 수로 읽히지 않게 지난 때를 함께 적는다 */
  unconfirmedReviews: (n: number) => `삭제 당시 확인 대기 ${num(n)}장`,
  /* 상태 */
  state: {
    accepted: '접수됨',
    running: '검사 중',
    paused: inputState.stopped,
    stopping: '중지하는 중',
    completed: '완료',
    aborted: '중지됨',
    failed: '실패',
    needs_review: '재검토 필요',
  },
  /** 결과를 지금 저장할 수 없어 기다리는 검사의 상태 (waitsForFile). 오늘·검사 목록·검사 화면이 같은 말을 쓴다. */
  waitingState: '저장 대기',
  processingDone: '처리 완료 · 확인 대기',
  /** 지금은 재검인 합격이 판정 당시에 받은 판정 (서버 recordedVerdict, 파일의 열 이름은 ‘당시 판정’) */
  recordedVerdict: (word: string) => `당시 판정: ${word}`,
  secondCheckPending: '두 사람 확인 대기',
  /** 첫 판정 뒤에 적는 지금 상태 */
  secondCheckWaits: '두 번째 확인 대기',
  secondCheckAgreed: '두 사람 확인 동의',
  secondCheckDifference: '두 사람 확인 · 다른 의견',
  secondCheckUnmatched: '두 사람 확인 · 기록 대조 필요',
  secondCheckSummary: (pending: number, agreed: number, disagreed: number, unmatched: number) =>
    [
      `현재 판정 · 두 사람 확인 대상 ${num(pending + agreed + disagreed + unmatched)}장 중 대기 ${num(pending)}장`,
      `동의 ${num(agreed)}장`,
      disagreed > 0 && `다른 의견 ${num(disagreed)}장`,
      unmatched > 0 && `대조 불가 ${num(unmatched)}장`,
    ]
      .filter(Boolean)
      .join(' · '),
  /** 두 번째 의견을 저장할 때까지 그 계정에 첫 확인자의 이름과 의견을 표시했는지 (서버가 의견과 함께 저장한 사실) */
  secondOpinionBasis: {
    hidden: '첫 확인자의 이름과 의견을 표시하지 않음',
    readable: '첫 확인자의 이름과 의견을 표시했거나 확인할 수 없음',
    unknown: '첫 확인자의 이름과 의견 표시 여부 기록 없음',
  },
  secondCheckNext: '다른 사람이 두 번째로 확인합니다.',
  secondCheckList: '두 사람 확인 대기 사진',
  secondCheckListHint:
    '첫 판정에 관계없이 대기 중인 사진을 번호순으로 표시합니다. 다른 사람이 맡은 사진과 본인이 먼저 판정한 사진도 포함합니다.',
  secondCheckPages: '두 사람 확인 대기 사진의 쪽',
  secondCheckRefresh: '첫 쪽 다시 보기',
  secondCheckPageEmpty: '이 쪽에 남은 대기 사진이 없습니다.',
  firstReviewer: '첫 확인자',
  firstDecision: '첫 판정',
  secondCheckAsk: '프로젝트 담당자와 판정 이력을 대조하십시오.',
  /* 실행 화면 */
  runTitle: {
    accepted: '검사를 시작하는 중입니다',
    running: '검사하는 중입니다',
    waiting: '검사가 결과를 저장할 수 있을 때까지 기다리는 중입니다',
    stopping: '검사를 중지하는 중입니다',
    done: '검사를 마쳤습니다',
    secondCheck: '첫 판정을 마쳤습니다',
    heldReject: '검사를 마쳤지만 재검이 남아 있습니다',
    heldPass: '검사를 마쳤지만 재검이 남아 있습니다',
    attention: '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    aborted: '검사를 중지했습니다',
    abortedAttention: '검사를 중지했고 확인할 사진이 남아 있습니다',
    failed: '검사가 중단되었습니다',
    watching: '실시간으로 검사하는 중입니다',
    paused: '실시간 검사를 일시 정지했습니다',
    needsReview: '자동 검사 후 다시 판정할 사진이 있습니다',
  },
  /** 합격으로 판정했지만 같은 사진의 불합격이 유지되어 재검인 사진. 그 불합격을 판정한 사람만 해제할 수 있다. */
  heldReject: (n: number) =>
    `재검 ${num(n)}장은 다른 검사에서 같은 사진을 불합격으로 판정한 사람이 다시 합격으로 판정해야 합격이 됩니다. 다른 사람이 합격으로 판정해도 재검으로 유지됩니다.`,
  /** 두 사람 확인을 쓰지 않아도 재검인 합격: 남아 있는 두 번째 사람의 답이 다르거나 판정 기록을 확인할 수 없다. */
  heldPass: (n: number) =>
    `재검 ${num(n)}장은 합격으로 판정했지만 두 번째 사람의 다른 의견이 남아 있거나 판정 기록을 확인할 수 없는 사진입니다. 아래 목록에서 사진을 열어 사유를 확인하고 다시 판정하십시오.`,
  runLead: {
    running:
      '화면을 닫아도 서버에서 검사는 계속됩니다. 처리한 사진부터 아래에서 확인할 수 있습니다.',
    stopping: '진행 중인 사진 한 장까지 기록한 뒤 멈춥니다.',
    done: '모든 사진을 처리했고 재검으로 남은 사진이 없습니다.',
    secondCheck:
      '두 사람 확인을 사용합니다. 사람이 합격으로 확정한 사진은 모두 다른 사람이 한 번 더 확인할 때까지 재검으로 남습니다.',
    attentionWithSecond: (n: number, total = n) =>
      `${recheckPart(n, total)}을 판정하십시오. 합격으로 확정한 사진은 다른 사람이 한 번 더 확인할 때까지 재검으로 남습니다.`,
    attention: (n: number, total = n) =>
      `${recheckPart(n, total)}을 사람이 모두 확인해야 최종 판정이 끝납니다.`,
    watching:
      '화면을 닫아도 서버가 폴더를 계속 지켜봅니다. 불합격과 재검은 아래에서 바로 확인하십시오.',
    paused: '일시 정지를 풀기 전에는 새 사진을 판정하지 않습니다.',
    needsReview: (n: number) =>
      `이전 검사에서 이어받은 판정 중 ${num(n)}장은 판정의 근거가 바뀌었습니다. 사람이 이 사진을 모두 다시 확인해야 최종 판정이 끝납니다.`,
    aborted:
      '처리한 사진의 결과는 그대로 볼 수 있습니다. 처리하지 못한 사진은 판정되지 않았습니다.',
    abortedAttention: (n: number, total = n) =>
      `처리하지 못한 사진은 판정되지 않았고, ${recheckPart(n, total)}은 아직 확인되지 않았습니다.`,
    failed:
      '처리한 사진의 결과만 남아 있습니다. 아래 합격 수를 전체 검사 결과로 사용하지 마십시오.',
  },
  progressAria: '검사 진행',
  progressText: (done: number, total: number) => `${num(total)}장 중 ${num(done)}장 처리`,
  unprocessed: (n: number) => `처리하지 못한 사진 ${num(n)}장`,
  cancel: '검사 중지',
  cancelling: '중지하는 중…',
  cancelConfirmTitle: '검사를 중지하시겠습니까?',
  cancelConfirmBody:
    '진행 중인 사진 한 장까지 기록하고 멈춥니다. 처리한 사진의 결과는 남고, 나머지는 판정되지 않습니다.',
  cancelKeep: '계속 검사',
  cancelConfirm: '중지',
  cancelFailed: '검사를 중지하지 못했습니다.',
  runLoadFailed: '이 검사를 불러오지 못했습니다.',
  runNotFound: '이 검사를 찾을 수 없습니다. 검사 목록에서 다시 여십시오.',
  /* 요약 */
  summaryAria: '판정별 사진 수',
  verdict: { OK: '합격', NG: '불합격', REVIEW: '재검' },
  reviewPending: '확인 대기',
  unprocessedTile: '처리하지 못한 사진',
  decided: (n: number) => `확정 ${num(n)}장`,
  policyTitle: '이 검사가 쓴 판정 기준',
  policyModel: (id: string) => `모델 ${id}`,
  policyNg: (pct: string) => `불합격: 영역 확률 ${pct} 이상`,
  policyBox: (pct: string) => `불합격: 박스 확신도 ${pct} 이상`,
  policyReview: (low: string, high: string) => `재검: ${low} 이상 ${high} 미만`,
  policyBelow: (pct: string) => `합격 후보: ${pct} 미만`,
  policyTrial: '비운영 검사에서는 합격 후보도 재검합니다. 현장 판정으로 쓰지 마십시오.',
  policyScore: (score: string) => `합격 후보: 이상 점수 ${score} 미만`,
  policyAnomalyReject: (score: string) => `불합격 후보: 이상 점수 ${score} 이상`,
  policyAnomalyNone: '자동 불합격 기준 없음 · 합격 후보 기준 이상은 재검합니다.',
  policyAnomalyUnknown: '자동 불합격 기준 기록 없음',
  policyAnomalyReview: '재검: 합격 후보 기준 이상, 불합격 후보 기준 미만',
  policyAnomalyNormal: '참조 사진: 양품',
  policyMode: {
    inspection: '합격/불합격/재검으로 판정합니다.',
    sorting: '종류를 분류하고, 확신이 낮거나 처리하지 못한 사진은 재검으로 보냅니다.',
  },
  policyUnknown:
    '이 검사에 쓴 판정 기준의 값은 표시할 수 없습니다. 기준은 결과 화면에서 확인하십시오.',
  policyModelAt: (name: string, when: string | null, number: string) => {
    const numberOnly = name === training.modelByNumber(number);
    const label = numberOnly || name === '학습 모델' ? name : `모델 ${name}`;
    const time = when ? `${name.endsWith(` · ${when}`) ? '' : ` · ${when}`}에 학습` : '';
    return `${label}${time}${number && !numberOnly ? ` · ${training.modelNumber(number)}` : ''}`;
  },
  policyCurrentModelName: (name: string) => `현재 모델 이름: ${name}`,
  policyModelMissing: (when: string | null) =>
    `모델 목록에서 이 모델을 찾지 못했습니다${when ? ` (${when}에 학습)` : ''}`,
  policyNormal: (label: string) => `양품 이름표: ${label}`,
  policyPass: (pct: string) => `합격으로 예측한 사진: 확신도 ${pct} 미만이면 재검`,
  policyPassAll: '합격으로 예측한 사진: 모두 재검으로 보냄 (자동 합격 보류)',
  policyDefect: (pct: string) => `불량으로 예측한 사진: 확신도 ${pct} 미만이면 재검`,
  policySorting: (pct: string) => `종류 예측: 확신도 ${pct} 미만이면 재검`,
  policySuspended: '자동 합격 보류 중: 합격이 될 사진도 재검으로 보냅니다.',
  policyAllowed: '자동 합격을 허용한 검사입니다.',
  policyOverride: (actor: string) =>
    `${actor} 계정이 이 검사를 접수할 때 자동 합격 예외를 허용했습니다. 그 예외는 더 이상 판정에 쓰지 않습니다.`,
  policyFrozen:
    '위 기준은 검사 접수 시점의 기록입니다. 각 사진은 판정할 때의 운영 모델과 설정으로 판정합니다. 자동 불합격이 중지되면 이후의 불합격 후보를 재검으로 보냅니다.',
  policyMissing:
    '이 검사는 접수 시점의 판정 기준이 기록되지 않았습니다. 지금의 기준은 결과 화면에서 확인하십시오.',
  runSourceFolder: (folder: string) => `서버 폴더 '${folder}'`,
  runSourceWatch: (folder: string) => `실시간 검사 · 서버 폴더 '${folder}'`,
  runSourceUpload: (n: number) => `올린 사진 ${num(n)}장`,
  thumbHeader: '사진',
  rowFailed: '이 사진을 열 수 없습니다.',
  policyChange: '현재 판정 기준은 결과 화면에서 확인할 수 있습니다.',
  policyLink: '결과 화면',
  /* 목록 */
  filterLabel: '판정으로 거르기',
  initialFilter: '자동 판정으로 거르기',
  initialFilterHelp:
    '처음 검사한 판정으로 찾습니다. 표의 판정과 위 장수는 사람이 확정한 결과를 반영합니다.',
  withdrawnFilterHelp:
    '처음 검사한 판정으로 찾습니다. 원본이나 모델 문제로 판정을 사용할 수 없는 사진은 재검에 포함합니다. 표의 판정과 위 장수에는 사람이 확정한 결과를 반영합니다.',
  withdrawnVerdict: '모델 판정 사용 중지',
  withdrawnReviewed: '모델 판정은 사용하지 않습니다. 작업자가 확정한 판정을 적용했습니다.',
  currentFilterHelp: '사람이 확정한 결과를 반영합니다. 사진 번호는 바뀌지 않습니다.',
  filterAttention: '재검·불합격',
  filterAll: '전체',
  filterCount: (label: string, n: number) => `${label} ${n}`,
  listTitle: '검사한 사진',
  listLead: '불합격과 재검을 먼저 보입니다. 번호는 서버가 매긴 사진 번호이며 바뀌지 않습니다.',
  listEmpty: '아직 처리한 사진이 없습니다.',
  listRefreshing: '검사한 사진 목록을 갱신하는 중입니다.',
  reviewLoading: '확인할 사진을 불러오는 중입니다. 잠시 후 확인을 시작할 수 있습니다.',
  listEmptyFilter: '이 판정의 사진이 없습니다.',
  listFailed: '검사 결과를 불러오지 못했습니다.',
  loadMore: '더 보기',
  loadingMore: '불러오는 중…',
  shown: (shown: number, total: number) => `${num(total)}장 중 ${num(shown)}장 표시`,
  rowNo: (id: number) => `No. ${id}`,
  rowAria: (id: number, name: string, verdict: string) => `${id}번 ${name}, ${verdict}`,
  decisionDone: (decision: string, who: string | null) =>
    `${decision}으로 확정${who ? ` · ${who}` : ''}`,
  /** 두 번째 사람을 기다리는 합격: 첫 사람이 한 말이며 확정이 아니다 */
  firstSaid: (decision: string, who: string | null) =>
    `첫 판정: ${decision}${who ? ` · ${who}` : ''}`,
  decisionClosed: (who: string | null) =>
    `처리 불가 마감 · 불합격으로 확정${who ? ` · ${who}` : ''}`,
  decisionPart: '부품 직접 확인',
  /** 도우미의 승인 카드로 기록한 판정: 사람의 이름 옆에 붙인다 */
  viaAssistant: (who: string) => `${who} (도우미 승인)`,
  /** 사진 없이 남은 기록을 사람이 닫은 상태. 판정이 아니다. */
  handledStatus: '처리 완료 · 검사하지 못함',
  decisionPending: '확인 대기',
  decisionReturned: '의견이 갈려 재검 대기',
  decisionRecheck: '재검토 필요',
  decisionAutomatic: { OK: '자동 합격', NG: '자동 불합격' },
  decisionSorted: '자동 분류',
  decisionWaiting: '판정 대기',
  reasonNotice: '이유',
  /* 재검 이유 코드 (첫날 판정 경로의 이유는 messages.routing.ts) */
  reasons: {
    ...regionReasons,
    ...routingReasons,
    unsupported_depth: '채널당 8비트를 초과해 판정에 사용할 수 없습니다.',
    multiple_frames: '한 파일에 사진이 여러 장 있어 판정에 사용할 수 없습니다.',
    legacy_model_inputs:
      '학습 또는 평가 사진을 온전히 읽지 못한 모델입니다. 모델 판정을 사용하지 않고 원본을 직접 확인해야 합니다.',
    too_large: '사진이 너무 커서 판정하지 못했습니다.',
    processing_failed: '모델이 이 사진을 처리하지 못했습니다.',
    unreadable: '사진을 열 수 없습니다.',
    replaced_before_inspection:
      '검사하기 전에 같은 이름의 새 사진으로 바뀌어 이 사진을 검사하지 못했습니다.',
    removed_before_inspection:
      '검사하기 전에 폴더에서 사진이 없어져 이 사진을 검사하지 못했습니다.',
    stopped_before_inspection:
      '검사 전에 중지되었습니다. 모델이 판정하지 않은 사진이므로 사람이 판정합니다.',
    stopped_without_copy:
      '검사 전에 중지되었습니다. 보관한 사진이 없어 이 사진을 검사하지 못했습니다.',
    kept_photo_unused:
      '보관한 사진을 검사에 쓰지 못해 이 사진을 검사하지 못했습니다. 보관한 파일은 삭제하지 않았습니다.',
    secured_copy_changed:
      '사본을 확보한 뒤 파일 내용이 바뀌거나 파일이 없어져 이 사진을 검사하지 못했습니다.',
    no_completion_signal:
      '사진이 들어오는 방식이 ‘기본’이어서 저장이 끝난 파일인지 확인할 수 없습니다. 합격 후보는 사람이 확인합니다.',
    model_files_changed: modelFilesNotice,
    learning_check_failed: learningUnchecked,
    model_files_unconfirmed:
      '운영 모델의 파일이 이 사진을 판정한 파일과 같은지 확인되지 않아 사람이 판정을 확인합니다.',
    automatic_pass_suspended:
      '사진 점수가 불합격 기준보다 낮습니다. 실험용 모델은 자동 합격을 보류하므로 이 사진을 재검으로 보냈습니다.',
    unverified_empty_detection: '불량이 없다고 확인할 근거가 부족해 재검으로 보냈습니다.',
    box_limit: '찾은 박스가 너무 많아 재검으로 보냈습니다.',
    independent_defect_missed: '따로 둔 시험의 불량을 합격으로 판정해 자동 합격을 보류합니다.',
    miss_bound_exceeded: '불량을 놓칠 위험이 목표 이내라고 확인할 수 없어 자동 합격을 보류합니다.',
    anomaly_review_band: '이상 점수가 합격 후보 기준과 불합격 기준 사이에 있어 사람이 판정합니다.',
    anomaly_no_reject: '합격 후보가 아니며 자동 불합격 기준이 없어 사람이 판정합니다.',
    suspected_capture_fault:
      '촬영 이상이 의심됩니다. 빈 화면, 잡음 또는 학습한 부품과 전혀 다른 사진일 수 있어 불량으로 단정하지 않고 사람이 확인하며 합격시키지 않습니다.',
    normal_label_required: '양품 이름표가 정해지지 않아 재검으로 보냈습니다.',
    normal_label_changed:
      '양품 이름표가 바뀌어 자동 합격을 보류합니다. 사람이 판정을 확인하십시오.',
    no_training_pass_cutoff:
      '학습 사진으로 합격 기준을 정하지 못한 모델이므로 재검으로 보냈습니다.',
    trained_from_nothing:
      '사전 학습 파일 없이 만든 모델은 합격 기준을 정하지 못하므로 재검으로 보냈습니다.',
    model_without_pass_cutoff: '합격 기준을 정하지 않는 종류의 모델이므로 재검으로 보냈습니다.',
    label_added_after_training:
      '학습에 없던 불량 이름표가 붙은 사진이 있어 자동 합격을 보류합니다. 새 불량 사진을 포함해 다시 학습하십시오.',
    more_than_two_labels:
      '이전 버전에서 이름표 3개 이상으로 학습한 모델에는 합격 기준이 없으므로 재검으로 보냈습니다.',
    field_confirmation: '현장 확인을 위해 사람이 판정합니다.',
    trial_run: '비운영 검사입니다. 운영 모델로 지정하지 않은 모델을 사용해 사람이 판정합니다.',
    no_independent_defect_check: '따로 둔 시험의 불량 점수가 없어 자동 합격을 보류합니다.',
    calibration_defect_missed: '기준 설정 사진의 불량을 놓쳐 자동 합격을 보류합니다.',
    model_evidence_unavailable: '모델의 판정 근거를 읽지 못했습니다.',
    engine_error: '모델이 이 사진을 판정하지 못했습니다.',
    confirmed_pass_miss: '합격 후보에서 불량을 확인해 자동 합격을 중지했습니다.',
    unmeasured_pass_miss: '현장 표본에서 제외한 합격 후보에 불량이 있어 자동 합격을 중지했습니다.',
    overdue_audit: '확인 기한을 넘긴 무작위 표본이 있어 자동 합격을 보류했습니다.',
    unverifiable_inputs:
      '학습과 기준 설정에 사용한 사진을 확인할 수 없어 자동 합격을 보류했습니다.',
    scratch_initialization: '사전 학습 파일 없이 만든 모델이라 자동 합격을 보류했습니다.',
    rotated_pass_not_offered: rotatedPassNotOffered,
    insufficient_localization:
      '검증에서 불량 위치를 찾는 성능을 충분히 확인하지 못해 자동 합격을 보류했습니다.',
  } as Record<string, string>,
  reasonUnknown: '재검 사유를 확인할 수 없습니다. 원본을 확인하고 판정하십시오.',
  failClosed:
    '사진을 읽거나 판정하는 중 오류가 나면 합격으로 세지 않고 재검으로 둡니다. 사람이 확인하기 전에는 검사가 끝난 것으로 보지 않습니다.',
  unprocessedNext:
    '처리하지 못한 사진은 판정과 재검 목록에 포함되지 않습니다. 원본을 확인하고 새 검사를 시작하십시오.',
  nextInspection: '새 검사 준비',
  /* 확인하기 (한 장씩) */
  reviewStart: '확인 시작',
  reviewStartNone: '확인할 사진이 없습니다.',
  reviewTitle: '한 장씩 확인',
  reviewClose: '목록으로',
  reviewToday: '오늘로 돌아가기',
  reviewListMachine: (filter: string) => `자동 판정 중 ${filter}`,
  reviewListCarried: { without: '이어받은 판정 제외', only: '이어받은 판정만' },
  reviewDirect: '바로 연 사진',
  reviewDirectHelp: '목록 순서와 관계없이 먼저 연 사진입니다.',
  reviewListHelp: '확정한 재검 사진은 대기 사진 뒤로 이동합니다.',
  sortedKind: (name: string) => `분류 · ${name}`,
  closedFailure: '불합격 마감',
  sortingOrder: '재검 사진부터 번호 순으로 확인합니다. 사진의 종류를 선택하여 확정하십시오.',
  sortingPrediction: (label: string, score: string | null) =>
    `모델 예측 · ${label}${score ? ` (확신도 ${score})` : ''}`,
  sortingPolicy:
    '검사 접수 시점에 기록된 기준입니다. 종류 분류에는 자동 합격 기준을 적용하지 않습니다.',
  sortingTrial: '비운영 검사 기록입니다. 현장 판정이나 출하 근거로 사용하지 마십시오.',
  reviewOrder: '재검, 불합격, 확정한 재검, 합격 순서입니다. 번호는 바뀌지 않습니다.',
  reviewPrev: '이전',
  reviewNext: '다음',
  overlayOn: '찾은 영역 표시(테두리)',
  paintOn: '기준 이상 영역에 색 표시',
  paintEmpty: '기준 이상 영역 없음',
  paintFailed: '색 표시를 불러오지 못했습니다. 껐다가 다시 켜십시오.',
  openPreview: '새 창에서 사진 보기 (긴 변 최대 2,560픽셀)',
  checkSource: '원본 파일을 확인하십시오. 손상된 사진은 다시 촬영하여 새 검사에서 확인하십시오.',
  candidateTitle: '검사할 위치 후보',
  candidateLine: (n: number, x: number, y: number, w: number, h: number, peak: string) =>
    `후보 ${n}: 가로 ${x}~${x + w}, 세로 ${y}~${y + h} 픽셀 · 가장 높은 점수 ${peak}`,
  candidateNote:
    '후보 박스는 검사할 위치를 좁혀 줄 뿐 불량의 위치를 확정하지 않습니다. 박스 안에 정상 배경이 들어갈 수 있습니다.',
  candidateNone: '표시할 후보가 없습니다.',
  experimentalTag: '실험용',
  experimentalNote:
    '실험용 패치 모델의 결과입니다. 자동 출하나 무인 합격 판정의 근거로 쓰지 말고, 사람이 후보 위치를 확인하는 용도로만 쓰십시오.',
  overlayHint: '불량으로 찾은 위치입니다.',
  decideOk: '합격으로 확정',
  decideNg: '불합격으로 확정',
  decideClass: (cls: string) => `종류 확정 · ${cls}`,
  sorted: (cls: string, who: string | null) => `종류 확정 · ${cls}${who ? ` · ${who}` : ''}`,
  lastSorted: (photo: string, cls: string) =>
    `${photo} · 종류 확정 · ${cls} · 서버에 기록했습니다.`,
  decideNote:
    '확정을 누르면 서버에 판정을 보냅니다. 저장한 판정은 되돌릴 수 있습니다. 확정과 되돌리기 모두 담당자와 시각을 기록합니다.',
  /** 방금 확정한 사진의 번호를 앞에 둔다: 다음 사진으로 넘어간 뒤에도 어느 사진의 확정인지 보인다. */
  lastRecorded: (photo: string, decision: string) =>
    `${photo} · ${decision}으로 확정해 서버에 기록했습니다.`,
  /** 합격을 기록했으나 지금 판정은 재검인 사진 (두 번째 확인을 기다리거나 지금 내보낼 수 없는 합격) */
  lastWaiting: (photo: string, decision: string) =>
    `${photo} · ${decision} 판정을 서버에 기록했습니다. 지금 판정은 재검입니다.`,
  undo: '확정 되돌리기',
  /** 다른 사람이 확정한 판정에서 되돌리기 대신 보이는 단추. 되돌리지 않고 다른 의견으로 기록한다. */
  undoAsDisagreement: '다른 의견으로 기록',
  undoDisagreementHint:
    '다른 사람이 확정한 판정은 되돌리지 않습니다. 단추를 누르면 되돌리기가 아니라 그 판정에 대한 다른 의견으로 기록되며, 그 판정과 다른 의견이 함께 남고 이 사진은 다시 재검 대기가 됩니다.',
  undoDisagreementArmed:
    '되돌리기가 아닙니다. 다른 사람이 확정한 판정에 대한 다른 의견으로 기록합니다. 기록하려면 한 번 더 누르십시오.',
  undoDisagreed:
    '다른 의견으로 기록했습니다. 확정을 되돌린 것이 아니며, 앞선 판정과 다른 의견이 함께 기록에 남았습니다. 이 사진은 다시 재검 대기입니다.',
  undoHint: '되돌리면 이 사진은 다시 재검 대기가 되고, 되돌린 기록이 남습니다.',
  /** 다른 사람의 불합격이 남아 있는 사진에 합격을 누르면 확정이 아니라 다른 의견으로 기록된다. */
  decidedAsDisagreement:
    '다른 사람의 불합격 판정이 남아 있어 합격을 확정하지 않고 다른 의견으로 기록했습니다. 재검 대기이며, 담당자가 양품으로 정리해도 불합격을 낸 사람이 판정을 거두거나 한 사람이 더 양품으로 확인해야 합격이 됩니다.',
  /** 다른 사람의 합격을 기다리던 사진에 불합격을 누르면 두 번째 확인의 다른 의견으로 기록된다. */
  rejectedAsDisagreement:
    '다른 사람의 합격 판정과 달라 다른 의견으로 기록했습니다. 재검 대기이며, 담당자가 양품으로 정리해도 불합격을 낸 사람이 판정을 거두거나 한 사람이 더 양품으로 확인해야 합격이 됩니다.',
  /** 기록했지만 다른 까닭으로 사진이 재검에 남은 경우 */
  decidedStaysReview:
    '판정을 기록했으나 확정되지 않았습니다. 이 사진은 재검 대기입니다. 화면에 표시된 이유를 확인하십시오.',
  /** 담당자의 이견 정리 (서로 다른 두 판정 중 남길 판정과 사유를 기록한다) */
  settle: {
    title: '이견 정리',
    both: (first: string, other: string) =>
      `먼저 기록한 의견은 ${first}, 다른 사람의 의견은 ${other}입니다.`,
    one: (first: string) => `먼저 기록한 의견은 ${first}이며, 다른 의견이 기록되어 있습니다.`,
    note: '두 판정을 확인하고 남길 판정과 그 사유를 기록하십시오. 정리한 판정과 사유는 판정 이력에 남습니다.',
    choice: '남길 판정',
    reason: '정리 사유',
    reasonHint: '판단 근거를 500자 이내로 입력하십시오.',
    submit: '이견 정리 기록',
    saving: '기록하는 중…',
    done: (decision: string) =>
      `이견을 정리했습니다. ${decision} 판정과 사유를 판정 이력에 기록했습니다.`,
    /** 두 사람 확인 중 양품 정리는 담당자 한 사람의 양품 의견이다 (서버의 second_check_pending). */
    waiting:
      '이견 정리(양품)를 저장했습니다. 두 사람 확인 대상이어서 정리한 담당자가 아닌 다른 한 사람이 양품으로 확인할 때까지 재검으로 남습니다.',
    nothing: '정리할 이견이 없습니다. 최신 판정을 다시 확인하십시오.',
    lastTitle: '마지막 이견 정리',
    last: (decision: string, who: string | null, at: string | null) =>
      [decision, who, at].filter(Boolean).join(' · '),
    lastReason: (reason: string) => `정리 사유: ${reason}`,
    changedSince: '이 정리 뒤에 다른 의견이 기록되었습니다. 남길 판정을 다시 정하십시오.',
    unchanged: '정리한 판정과 다른 의견이 새로 기록되면 다시 정리할 수 있습니다.',
    /** 합격으로 정리하는 첫 누름. rejects는 지금 불합격이라는 사람의 의견 수다 (0이면 이전 서버이거나 세지 못했다). */
    passArmed: (rejects: number) =>
      `${rejects > 0 ? `불합격 의견 ${num(rejects)}건이 있는` : '이견이 있는'} 이 사진을 합격으로 정리합니다. 사진을 다시 보고 양품이 확실할 때만 한 번 더 누르십시오.`,
    submitAgain: '한 번 더 누르면 합격으로 정리',
    held: (until: string | null) =>
      `다른 사람이 맡아 확인하는 사진이어서 ${until ? `늦어도 ${until}까지는` : '맡기가 풀릴 때까지'} 이견을 정리할 수 없으며, 먼저 정리해야 하면 프로젝트 설정의 ‘맡은 확인’에서 넘겨받으십시오.`,
    undo: '이견 정리 되돌리기',
    undone:
      '이견 정리를 되돌렸습니다. 이 사진은 다시 이견 정리를 기다리며, 되돌린 기록이 남았습니다.',
    undoneOther:
      '이견 정리를 되돌렸습니다. 화면에 표시된 판정을 확인하십시오. 되돌린 기록이 남았습니다.',
  },
  undoAutomaticHint:
    '되돌리면 이 확정 전에 사람이 확정한 판정이 다시 적용되고, 없으면 재검 대기가 됩니다. 사람이 판단한 사진은 모델의 자동 합격으로 돌아가지 않습니다. 모델이 불합격으로 본 사진의 합격을 되돌리면 자동 불합격으로 돌아갑니다. 판정 근거가 바뀌어 재검토가 필요한 사진도 재검 대기가 됩니다. 되돌린 기록은 남습니다.',
  undoing: '되돌리는 중…',
  dismiss: '닫기',
  undone: '확정을 되돌렸습니다. 이 사진은 다시 재검 대기이며, 되돌린 기록이 남았습니다.',
  undoAutomatic: '확정을 되돌렸습니다. 자동 판정으로 돌아갔으며 되돌린 기록이 남았습니다.',
  /** 되살아난 합격이 두 사람 확인을 다시 기다린다. 적용되었다고 하지 않는다. */
  undoRestoredWaiting:
    '확정을 되돌렸습니다. 앞선 합격 판정이 두 사람 확인을 기다리므로 이 사진은 재검입니다. 되돌린 기록이 남았습니다.',
  undoRestored:
    '확정을 되돌렸습니다. 이 확정 전에 사람이 확정한 판정이 다시 적용되었으며 되돌린 기록이 남았습니다.',
  auditTitle: '확정 기록',
  auditLine: (who: string | null, at: string | null) =>
    `${who ?? '알 수 없는 사용자'}${at ? ` · ${at}` : ''}`,
  policyChanged:
    '이 검사의 판정 기준이 다른 곳에서 바뀌어 확정을 기록하지 않았습니다. 최신 내용을 다시 불러왔으니 확인한 뒤 다시 확정하십시오.',
  claimOther: '다른 사람이 맡음',
  claimMine: '내가 맡음',
  mineHint: '오늘의 재검 확인에서 맡기를 해제할 수 있습니다.',
  allClaimed:
    '확인 대기 사진은 모두 다른 사람이 맡았습니다. 맡기가 해제되면 확인을 시작할 수 있습니다.',
  otherClaim: '다른 사람이 맡은 사진입니다. 확인할 다른 사진으로 이동하십시오.',
  otherUndo: '다른 사람이 맡은 사진은 되돌릴 수 없습니다.',
  changedReviewFailed:
    '변경된 판정을 불러오지 못해 확인을 잠시 멈췄습니다. 자동으로 다시 시도합니다.',
  /** 다른 사람이 맡은 재검을 확정하려 할 때 (서버 409 claimed) */
  claimedByOther:
    '다른 사람이 맡아 확인하는 사진입니다. 맡은 지 30분이 지나면 자동으로 풀리며, 담당자와 관리자는 프로젝트 설정의 맡은 확인에서 넘겨받을 수 있습니다.',
  revisionConflict:
    '이 사진이 다른 곳에서 먼저 확정되거나 되돌려져 기록하지 않았습니다. 최신 내용을 다시 불러왔으니 확인한 뒤 다시 시도하십시오.',
  carriedRevisionConflict:
    '이어받은 판정이 바뀌어 기록하지 않았습니다. 사진을 다시 확인한 뒤 확정하십시오.',
  noDecision: '되돌릴 확정이 없습니다. 이미 되돌려졌을 수 있어 최신 내용을 다시 불러왔습니다.',
  alreadyDecided:
    '이 사진은 이미 확정되었거나 재검 대기 상태가 아닙니다. 최신 상태를 다시 불러왔습니다.',
  decisionFailed: '확정을 기록하지 못했습니다.',
  runChanged: '검사 상태가 바뀌어 최신 내용을 다시 불러왔습니다. 다시 확인하십시오.',
  recording: '서버에 기록하는 중입니다.',
  photoLoadFailed: '사진을 불러오지 못했습니다.',
  missingOriginal:
    '재검으로 남겨 두고 부품을 따로 보관한 뒤 담당자에게 알려 원본을 복원하거나 새 검사에서 다시 촬영하십시오.',
  photoDecisionBlocked: '사진을 확인하기 전에는 판정을 확정할 수 없습니다.',
  photoLoading: '사진을 불러오는 중…',
  /* 결과 파일·복사 */
  outputTitle: '결과 저장',
  csv: '결과 파일(CSV) 내려받기',
  csvReceiving: '파일을 받는 중…',
  csvFailed: '결과 파일을 내려받지 못했습니다. 다시 시도하십시오.',
  csvNote:
    'Excel에서 열 수 있는 UTF-8 파일입니다. 자동 판정, 사람이 확정한 판정, 현재 판정과 재검토 사유를 구분합니다.',
  csvEmpty: '처리한 사진이 없어 CSV에 열 이름만 들어갑니다.',
  csvActive: 'CSV에는 내려받을 때까지 처리한 사진만 들어갑니다.',
  partialOutputTitle: '처리한 사진만 CSV와 복사 대상에 포함됩니다',
  partialOutput: (total: number, processed: number) =>
    `접수 ${num(total)}장 중 ${num(processed)}장을 처리했습니다. 미처리 ${num(total - processed)}장은 원본을 다시 검사하십시오.`,
  copyEmpty: '처리한 사진이 없어 복사할 수 없습니다.',
  /** 내려받는 결과 파일 이름의 종류 부분 */
  csvFileKind: '검사 결과',
  copyTitle: '판정별 폴더로 복사',
  copySorted:
    '검사가 끝나거나 중지된 뒤 사진을 종류별로 복사합니다. 처리하지 못해 불합격으로 마감한 사진은 ‘불합격 마감’ 폴더에, 재검 대기 중인 사진은 ‘재검’ 폴더에 담습니다. 복사할 때마다 새 하위 폴더를 만듭니다.',
  copyNote:
    '검사가 끝나거나 중지된 뒤, 현재 판정대로 사진을 합격·불합격·재검 폴더로 복사합니다. 요청마다 새 하위 폴더를 만들고, 나중에 판정이 바뀌면 사본도 현재 판정의 폴더로 옮깁니다.',
  copyFolderLabel: '판정별 복사 폴더',
  copyNone: '등록된 판정별 복사 폴더가 없습니다. 관리자에게 서버 폴더 등록을 요청하십시오.',
  copyNoneAdmin: '등록된 판정별 복사 폴더가 없습니다.',
  copyAction: '복사',
  copying: '복사하는 중…',
  copyActive: '검사가 끝난 뒤에 복사할 수 있습니다.',
  copyFailed: '복사하지 못했습니다.',
  copyPendingWarn: (n: number) => `재검 ${num(n)}장은 확정 전이어서 재검 폴더로 복사됩니다.`,
  /* 소리 */
  statusLive: (state: string, done: number, total: number) =>
    `${state}: ${num(total)}장 중 ${num(done)}장`,
} as const;

/** 실험용 패치 모델 (원본 해상도에서 결함 위치 후보를 표시하는 고급 모델) */
export const patch = {
  tag: '실험용',
  purpose: '불량이 의심되는 위치를 확인하는 용도입니다',
  note: '실제 사진 시험에서 자동 출하나 무인 합격 판정의 근거를 얻지 못했습니다.',
  reviewCount: (n: number) => `재검 ${num(n)}장`,
  allGoodRejected: (n: number, split: 'val' | 'test') =>
    `${split === 'val' ? '검증' : '시험'}에 쓴 양품 ${num(n)}장을 모두 불합격으로 판정했습니다`,
  rejectedSeparate: '과검출한 양품은 재검 수에 포함되지 않습니다. 불합격 사진을 확인하십시오.',
  reviewScope: (n: number, split: 'val' | 'test') =>
    `${split === 'val' ? '검증' : '시험'} 사진 ${num(n)}장 중 사람이 확인해야 하는 수입니다.`,
  noDefects: '불량 사진이 없어 놓친 불량을 확인할 수 없습니다.',
  noGood: '양품 사진이 없어 과검출을 확인할 수 없습니다.',
  beforeHold: (n: number) =>
    `자동 합격을 보류하기 전에는 불량 ${num(n)}장이 합격 후보였습니다. 이 수가 평가의 놓친 불량입니다.`,
  unverified: '자동 합격 보류 전의 판정 기록이 부족해 놓친 불량 수를 확인할 수 없습니다.',
  scoreHint:
    '사진 점수는 불량이 의심되는 정도입니다. 점수가 높을수록 불량에 가깝습니다. 판정에는 반올림 전 점수를 사용합니다.',
  reasons: {
    model_files_changed: modelFilesNotice,
    model_files_unconfirmed:
      '운영 모델의 파일이 이 사진을 판정한 파일과 같은지 확인되지 않아 사람이 판정을 확인합니다.',
    automatic_pass_suspended:
      '사진 점수가 불합격 기준보다 낮습니다. 실험용 모델은 자동 합격을 보류하므로 재검으로 판정했습니다.',
    processing_failed: '모델이 이 사진을 처리하지 못했습니다. 원본을 직접 확인하십시오.',
  } as Record<string, string>,
  evidenceTitle: '위치 후보와 점수 분포',
  heatToggle: '점수 분포 (사진 위에 색칠)',
  boxToggle: '검사 후보 박스',
  originalHint: '두 표시를 모두 끄면 원본 사진 그대로 보입니다.',
  openOriginal: '원본 사진 열기',
  candidateCount: (n: number) => `검사할 위치 후보 ${num(n)}개`,
  candidateNone: '표시할 위치 후보가 없습니다.',
  candidatesUnknown: '저장된 위치 후보 기록이 없습니다.',
  nextCandidate: '다음 위치 후보',
  previousCandidate: '이전 위치 후보',
  moreCandidates: (n: number) => `위치 후보 ${num(n)}개 더 보기`,
  heatUnavailable: '저장된 점수 분포가 없습니다.',
  heatFailed: '점수 분포를 불러오지 못해 바탕 사진을 표시합니다.',
  heatRetry: '점수 분포 다시 불러오기',
  heatHint:
    '점수 분포는 원본보다 작을 수 있습니다. 픽셀값을 표시할 때는 원본 사진을 기준으로 합니다.',
  heatPreview:
    '점수 분포는 원본보다 작을 수 있습니다. 미리 보기에서는 원본의 픽셀값을 표시하지 않습니다.',
  peakHint:
    '사진 전체는 사진 점수로 판정합니다. 위치 후보 안의 최고 점수가 기준 이상이어도 사진 점수가 기준 미만이면 재검입니다.',
  evidenceOpen: '사진을 누르면 평가 당시 사진과 저장된 위치 후보를 확대해 볼 수 있습니다.',
  evidencePartial: '평가 당시 사진을 확인할 수 있는 항목만 확대할 수 있습니다.',
  evidenceMissing: '평가 당시 사진 기록이 없습니다.',
  truth: (value: string) => `정답 ${value}`,
  noScore: '사진 점수를 측정하지 못했습니다.',
  zoom: '크게 보기',
  heatLoading: '점수 분포를 불러오는 중입니다.',
  candidateLine: (n: number, x: number, y: number, w: number, h: number, peak: string) =>
    `후보 ${n}: 가로 ${x}~${x + w}, 세로 ${y}~${y + h} 픽셀 · 가장 높은 점수 ${peak}`,
  candidateNote:
    '후보 박스는 검사할 위치를 좁혀 줄 뿐 불량의 위치를 확정하지 않습니다. 박스 안에 정상 배경이 들어갈 수 있습니다.',
  scoreLine: (score: string, threshold: string | null) =>
    `사진 점수 ${score}${threshold ? ` · 기준 ${threshold} 이상이면 불합격` : ''}`,
  noHeatmap: '점수 분포 사진이 없어 후보 박스만 보입니다.',
  /* 결과 화면 */
  eyebrow: (task: string, name: string) => `${name} · ${task}`,
  title: '실험용 모델의 결과입니다',
  headline: (defects: number, flagged: number) =>
    `불량 ${num(defects)}장 중 ${num(flagged)}장을 불합격으로 판정했습니다`,
  basisVal: (n: number) =>
    `검증 사진 ${num(n)}장 기준입니다. 이 사진은 모델을 고르는 데 쓰였으므로 실제 성능보다 좋게 보일 수 있습니다.`,
  basisTest: (n: number) =>
    `시험 사진 ${num(n)}장 기준입니다. 학습 중에 모델을 고르는 데 쓰지 않은 사진입니다.`,
  staleNote:
    '학습한 뒤에 사진이 바뀌었습니다. 숫자는 학습 때의 사진 기준이며, 다시 학습하면 새 사진 기준으로 바뀝니다.',
  defectLine: (defects: number, flagged: number, review: number) =>
    `불량 ${num(defects)}장 중 ${num(flagged)}장을 불합격으로 판정했고 ${num(review)}장은 재검입니다.`,
  goodLine: (good: number, flagged: number, review: number) =>
    `양품 ${num(good)}장 중 과검출 ${num(flagged)}장, 재검 ${num(review)}장입니다.`,
  passedDefect: (n: number) => `불량 ${num(n)}장을 합격으로 판정했습니다 (놓친 불량).`,
  thresholdLine: (t: string) => `판정 기준: 사진 점수 ${t} 이상이면 불합격입니다.`,
  noPassNote:
    '이 모델은 자동 합격을 보류하므로 합격으로 판정되는 사진이 없고, 불합격이 아닌 사진은 재검입니다.',
  photosTitle: '판정한 사진',
  photosLead: '불량을 불합격으로 찾지 못한 사진, 양품을 불합격으로 판정한 사진 순으로 보입니다.',
  colPhoto: '사진',
  colName: '파일',
  colTruth: '정답',
  colVerdict: '판정',
  colScore: '점수',
  truthDefect: '불량',
  truthGood: '양품',
  scoreNone: '–',
  splitVal: '검증',
  splitTest: '시험',
  tableCaption: '실험용 모델이 판정한 사진',
  noPhotos: '판정한 사진이 없습니다.',
  evidenceHere:
    '평가 당시 사진 기록이 없어 위치 후보와 점수 분포가 이 목록에는 표시되지 않습니다. 새 사진으로 위치 후보를 확인할 수 있습니다.',
  judgeTitle: '새 사진으로 위치 후보 보기',
  shown: (shown: number, total: number) => `${num(total)}장 중 ${num(shown)}장 표시`,
  showAll: (n: number) => `모두 보기 (${num(n)}장)`,
} as const;

/** 모델 패키지 */
export const modelPackage = {
  back: '운영 모델',
  backResult: '결과 확인',
  eyebrow: (name: string) => `${name} · 운영 · 모델`,
  title: '모델 패키지',
  lead: '학습을 마친 모델을 모델 파일과 실행 예제가 든 zip 하나로 내려받아, 이 서버 밖의 Python 환경에서 사진을 판정할 수 있습니다. 학습 사진은 포함하지 않습니다.',
  sortingLead:
    '모델과 실행 예제를 zip으로 내려받아 다른 Python 환경에서 사진을 종류별로 분류합니다. 학습 사진은 포함하지 않습니다.',
  sortingBody: '실행 예제는 고른 종류와 확신도를 표시합니다. 합격과 불합격은 판정하지 않습니다.',
  loadFailed: '패키지 화면을 불러오지 못했습니다.',
  toInspect: '폴더 검사로 이동',
  idleTitle: '패키지 만들기',
  idleBody:
    '패키지를 만들 때의 판정 기준을 저장합니다. 이후 기준을 바꾸면 패키지를 다시 만들어야 합니다. 독립 실행용 패키지는 서버의 표본 확인 기록을 조회할 수 없어 합격 후보를 항상 재검으로 보냅니다.',
  build: '패키지 만들기',
  building: '서버가 패키지를 만드는 중입니다…',
  buildingNote: '모델 파일 크기에 따라 시간이 걸릴 수 있습니다. 이 화면을 벗어나지 마십시오.',
  cancelBuild: '취소',
  buildCancelled: '패키지 만들기를 취소했습니다.',
  readyTitle: '패키지를 만들었습니다',
  trialBody:
    '운영 검사에 쓰지 않는 모델입니다. 모든 결과에 비운영 검사임을 표시합니다. 현장 판정이나 출하 근거로 사용하지 마십시오.',
  readyLead: (name: string, size: string) => `${name} · ${size}`,
  download: 'zip 내려받기',
  downloadRequested: '브라우저에 내려받기를 요청했습니다. 저장한 파일을 확인하십시오.',
  savedPolicy: (normal: string[]) =>
    (normal.length ? `이 파일의 양품 종류는 ‘${normal.join('’, ‘')}’입니다. ` : '') +
    '패키지를 만든 뒤 설정을 바꾸었다면 ‘다시 만들기’를 누르십시오.',
  rebuild: '다시 만들기',
  failedTitle: '패키지를 만들지 못했습니다',
  changedTitle: '패키지를 다시 확인해야 합니다',
  changed:
    '모델이나 판정 기준이 바뀌었습니다. 현재 모델과 기준을 확인한 뒤 패키지를 다시 만드십시오.',
  retry: '다시 시도',
  /* 내용 */
  contentsTitle: '패키지 내용',
  contentsLead: '이 패키지에 들어 있는 파일입니다.',
  fileCaption: '패키지에 들어 있는 파일',
  colFile: '파일',
  colSize: '크기',
  colRole: '용도',
  roles: {
    'model.onnx': '모델 파일',
    'recipe.json': '문자를 읽을 위치와 판정 규칙',
    'metadata.json': '이름표 순서, 입력 크기, 판정 기준',
    'LICENCE.txt': '가중치 이용 안내',
    'requirements.txt': '필요한 Python 패키지와 버전',
    'README.txt': '사용 방법',
    'predict.py': '사진 한 장을 판정하는 예제',
    'portable.py': '전처리와 후처리 모듈',
    'patchcore_tiles.py': '타일 처리 모듈',
    'photo_format.py': '사진의 밝기 단계와 장수 확인',
    'region_geometry.py': '검사 영역과 제외 영역 적용',
    'inspection_tiles.py': '검사 사진의 타일 처리',
    'segmentation_geometry.py': '불량 영역 분할의 좌표 계산',
    'oriented_portable.py': '회전 박스 후처리',
    'orientation.onnx': '회전 방향 모델',
    'patch_inspection.py': '작은 불량용 타일 검사',
    'dense_patch.py': '타일 안의 작은 불량 검사',
    'enhancement_portable.py': '사진 보정과 파생 표시',
    'enhancement.onnx': '사진 보정 모델',
    'Apache-2.0.txt': 'Apache-2.0 이용 허락 전문',
    'RealESRNet-LICENSE.txt': 'RealESRNet 이용 허락 전문',
  } as Record<string, string>,
  otherRoles: {
    'metadata.json': '모델 정보와 실행 환경',
    'predict.py': '사진 한 장 실행 예제',
  } as Record<string, string>,
  roleOther: '기타',
  /* 입력 규격 */
  contractTitle: '입력 규격',
  contractLead: '패키지 안의 metadata.json이 알려 주는 값입니다.',
  readingContract: '문자를 읽을 위치와 판정 규칙은 recipe.json에서 확인하십시오.',
  readingLicence: '이용 안내 (Apache-2.0.txt)',
  contractModel: '모델',
  contractEngine: '학습 엔진',
  contractInput: '입력 크기',
  contractInputValue: (w: number, h: number) => `${w} × ${h} 픽셀`,
  contractMean: '정규화 평균',
  contractStd: '정규화 표준편차',
  contractClasses: '이름표 순서',
  contractNormal: '양품 종류',
  contractPass: '양품 확신도 기준',
  contractReject: '불량 확신도 기준',
  contractConfidence: '확신도 기준',
  contractScore: '이상 점수 기준',
  exactScore: '반올림 전 기준값',
  approxScore: (score: number) => `약 ${score}`,
  contractPatch: '타일 불량 점수',
  contractSorting: '분류 결과',
  contractPassNote: '양품이나 불량으로 분류해도 확신도가 해당 기준보다 낮으면 재검합니다.',
  contractDefectValue: (pct: number) => `${pct}% 이상이면 불합격 후보`,
  anomalyLimits: (pass: number, reject: number | null) =>
    `이상 점수가 ${pass} 미만이면 합격 후보입니다. ${reject === null ? '자동 불합격 기준이 없습니다.' : `${reject} 이상이면 불합격 후보입니다.`} 두 후보에 들지 않는 사진은 재검으로 보냅니다.`,
  metadataLimits: '정확한 기준값은 metadata.json에 있습니다.',
  contractLocation: (pct: number, lower: number) =>
    `가장 높은 확신도가 ${pct}% 이상이면 불합격 후보입니다. ${lower}% 이상인 곳이 없으면 합격 후보입니다.` +
    (pct > lower ? ' 그 사이는 재검합니다.' : ''),
  contractPatchValue: (score: number) => `${score} 이상이면 불합격 후보`,
  contractRegion: '검사 영역',
  regionRevision: (revision: number, evaluated: boolean, normalChanged: boolean) =>
    `판 ${revision} · ${normalChanged ? '양품 이름표 변경 후 재평가 필요' : evaluated ? '평가 완료' : '평가 전'}`,
  regionMissing: '이 검사 영역으로 평가하지 않은 모델입니다',
  regionHeld: '검사 영역을 확인하십시오',
  rejectHeld: '자동 불합격 중지',
  rejectHeldBody:
    '이 패키지는 불합격 후보도 재검으로 보냅니다. 서버의 자동 판정 상태가 바뀌면 패키지를 다시 만들어 내려받으십시오.',
  contractAutoReject: '자동 불합격',
  contractRejectHeld: '중지 (불합격 후보도 재검으로 판정)',
  regionCheck: '서버에서 현재 검사 영역으로 다시 평가한 뒤 사용하십시오.',
  regionMask: '회색으로 가린 곳의 불량은 검사하지 않습니다.',
  restoreInput: '입력 사진',
  restoreInputValue: '원본을 RGB로 읽고 채널별로 0~255를 0~1로 바꿉니다.',
  restoreOutput: '저장 사진',
  restoreOutputValue:
    '원본과 같은 크기로 복원하고 아래에 파생 표시를 붙인 PNG입니다. 검사에는 원본을 사용하십시오.',
  contractThresholdValue: (pct: number) => `${pct}% (패키지를 만들 때의 값)`,
  contractSuspend: '자동 합격',
  contractSuspendYes: '보류 중 (합격이 될 사진은 재검으로 판정)',
  contractSuspendNo: '허용',
  contractSplits: '사진 구성',
  contractSplitValue: (split: string, n: number) => `${split} ${num(n)}장`,
  splitWord: { train: '학습', val: '검증', test: '시험' } as Record<string, string>,
  contractRuntime: '실행 환경',
  contractUnknown: '알려 주지 않음',
  runTitle: '사용 방법',
  runSetup: 'Python 3.13 환경에서 압축을 푼 폴더로 이동해 실행하십시오.',
  runInstall: 'python -m pip install -r requirements.txt',
  runInput: 'photo.jpg를 원본 사진의 파일 이름으로 바꾸십시오.',
  runCommand: 'python predict.py photo.jpg',
  runCommandRestoration: 'python predict.py photo.jpg derived.png',
  runReading:
    '위치별 판독 결과를 JSON으로 출력합니다. 모든 위치가 맞아도 사진은 재검(REVIEW)으로 보냅니다. 합격 후보의 사유는 automatic_pass_not_offered입니다.',
  runInspect: '검사 결과를 JSON으로 출력합니다. 합격 후보는 모두 재검으로 보냅니다.',
  runHeld:
    '합격 후보와 불합격 후보를 모두 재검으로 보냅니다. 불합격 후보는 결과의 사유에 reject_suspended가 표시됩니다.',
  runSort: '고른 종류와 확신도를 JSON으로 출력합니다.',
  runRestore:
    'derived.png는 새 파일 이름으로 지정하십시오. 원본과 이미 있는 파일에는 쓰지 않습니다.',
  /* 이용 안내 */
  licenceTitle: '이용 안내 (LICENCE.txt)',
  licenceLead: '패키지에 들어 있는 문서 그대로입니다.',
  licenceNotice:
    '패키지를 내려받는 것은 가중치·학습 사진·제3자 구성요소에 대한 이용 허락을 뜻하지 않습니다. 상업 이용과 재배포 가능 여부는 별도로 확인하십시오.',
  pretrained: '사전 학습 가중치를 사용했습니다.',
  pretrainedSource: (src: string) => `가중치 출처: ${src}`,
  pretrainedNo: '사전 학습 가중치를 사용하지 않았습니다.',
  size: formatModelSize,
  parseFailed:
    'zip을 내려받았지만 안의 내용을 읽지 못했습니다. 그래도 파일은 내려받을 수 있습니다.',
} as const;

/** 만들기: 고급 학습, 모델 목록, 후보 시험, 비교 */
export const training = {
  yes: '예',
  no: '아니요',
  advancedTitle: '고급 학습',
  advancedLead:
    '모델과 학습 설정을 직접 고르고 여러 조건을 시험할 수 있습니다. 학습을 마친 모델은 모델 목록에서 비교하십시오.',
  advancedEntryNote: '모델과 설정을 직접 정하거나, 만든 모델을 비교하거나, 후보를 시험합니다.',
  advancedOpen: '고급 학습 열기',
  improveTitle: '결과가 만족스럽지 않으면',
  improveLead:
    '고급에서 학습 기록을 비교하고 모델과 설정을 직접 정하거나 화질 개선을 시험할 수 있습니다.',
  improveOpen: '고급',
  tabEnhancement: '화질 개선',
  backToTrain: '학습',
  tabsLabel: '고급 학습 구역',
  tabSettings: '설정해서 학습',
  tabModels: '모델 목록과 비교',
  tabSearch: '후보 시험',
  recommended: '권장',
  recommendedNote:
    '권장 설정은 학습 화면의 학습 시작 버튼이 씁니다. 결과가 만족스럽지 않을 때만 바꾸십시오.',
  searchBanner: (runs: number, max: number) =>
    `후보 시험이 진행 중입니다 (후보 ${num(max)}개 중 ${runs}번째 학습). 끝나거나 중지될 때까지 새 학습을 시작할 수 없습니다.`,
  searchBannerOpen: '진행 보기',
  sectionSettings: '학습 설정',
  sectionContinue: '이전 모델에서 이어 학습',
  sectionModels: '모델 목록',
  sectionSearch: '후보 시험',
  /* 카탈로그 */
  catalogueLoading: '서버의 학습 설정을 불러오는 중…',
  catalogueFailed: '서버의 학습 설정을 불러오지 못했습니다.',
  catalogueEmpty: '이 작업에 쓸 수 있는 모델이 없습니다. 관리자에게 문의하십시오.',
  modelChoice: '모델',
  modelDefault: '기본',
  experimentalTag: '실험용',
  modelUse: (use: string) => `용도: ${use}`,
  modelUntrainable: '이 서버에서는 학습할 수 없습니다.',
  engineMissing: '서버에 학습 환경이 설치되어 있지 않습니다. 관리자에게 문의하십시오.',
  weightsMissing: '서버에 이 모델의 사전 학습 파일이 없습니다. 관리자에게 문의하십시오.',
  measurement: (ms: number, mb: string, size: number) =>
    `속도 ${timing.ms(ms)}/장 · 크기 ${mb} (CPU에서 ${size}픽셀로 잰 값)`,
  measurementNone: '참고용 속도와 크기 자료가 없습니다.',
  licenceCode: (name: string | null, status: string) =>
    `코드 이용 허락: ${name ?? '알 수 없음'}${status === 'approved' ? '' : ' (확인 필요)'}`,
  licenceNotice:
    '일부 모델의 사전 학습 파일은 이용 허락이 확정되지 않았습니다. 이 파일로 학습한 모델을 운영하거나 재배포하기 전에 이용 조건을 확인하십시오.',
  licenceWeight: {
    approved: (name: string | null) => `가중치 허락 확인됨${name ? ` (${name})` : ''}`,
    whenUsed: '사전 학습 파일 사용 시',
    unresolved: '가중치 허락 확인 필요',
  },
  licenceSource: (source: string) => `출처: ${source}`,
  pretrained: '사전 학습 가중치 사용',
  pretrainedHelp: '사진이 적을 때 도움이 될 수 있습니다. 가중치의 이용 허락을 확인해야 합니다.',
  pretrainedOnly: '이 모델은 사전 학습 가중치로만 학습합니다.',
  pretrainedOff: '현재 설정에서는 이 모델에 사전 학습 가중치를 사용하지 않습니다.',
  pretrainedContinue: '이전 모델의 가중치에서 이어 학습합니다.',
  /* 작은 결함용 타일 학습 (검출·분할) */
  tiles: {
    fold: '작은 불량용 타일 학습',
    foldOff: '기본 끔',
    foldOn: (size: string, overlap: string) =>
      overlap ? `켬 · ${size}px, 겹침 ${overlap}px` : `켬 · ${size}px`,
    lead: '사진을 서로 겹치는 타일로 나눠 학습하고, 검사할 때도 같은 타일로 판정합니다.',
    helps:
      '작은 불량이 많은 사진에서 놓친 불량이 줄어든 경우가 있었지만, 다른 사진에서는 나아지지 않았습니다.',
    costs: '학습은 약 2~3배, 사진 한 장 판정은 약 2~5배 오래 걸립니다.',
    how: '기본은 끔입니다. 켜서 학습했다면 운영 → 모델의 모델 목록에서 끈 모델과 같은 시험 사진으로 비교한 뒤 쓰십시오.',
    toggle: '사진을 타일로 나눠 학습',
    size: '타일 크기(원본 픽셀)',
    overlap: '겹침 폭(원본 픽셀)',
    sizeHelp: '사진 한 장에 타일이 64개를 넘으면 학습할 수 없습니다.',
    sizeOptions: (values: string) => (values ? `끔 또는 ${values}` : '끔'),
    overlapHelp: (max: number, min = 0) => `${min} ~ ${max}. 타일보다 작아야 합니다.`,
  },
  /* 설정 */
  settingsFold: '학습 설정 바꾸기',
  noPassLine: '합격 기준 없음',
  fixedSettings: '이 모델은 학습 설정이 고정되어 있습니다.',
  selectedTrainingModel: (model: string) => `선택한 모델 · ${model}`,
  experimentalFold: (n: number) => `실험용 모델 ${num(n)}개 보기`,
  settingsLead: '비워 둔 칸은 기본값으로 학습합니다.',
  rangeNote: (lo: number, hi: number) => `허용 범위 ${lo} ~ ${hi}`,
  choiceNote: (values: string) => `허용값 ${values}`,
  defaultPlaceholder: '기본값',
  defaultIs: (v: string) => `기본값 ${v}`,
  defaultUnknown: '자동으로 정함',
  defaultBeside: (v: string) => `기본값: ${v}`,
  settings: {
    inputSize: {
      label: '입력 크기',
      help: '클수록 작은 불량을 볼 수 있지만 느리고 GPU 메모리를 더 씁니다.',
    },
    tileSize: {
      label: '타일 크기',
      help: '큰 사진을 조각으로 나눠 봅니다. 0이면 사진 전체를 한 번에 봅니다.',
    },
    tileOverlap: {
      label: '겹침 폭',
      help: '이웃한 타일이 겹치는 픽셀 수입니다. 경계에 걸린 불량을 놓치지 않게 합니다.',
    },
    epochs: {
      label: '최대 회차',
      help: '학습 횟수의 상한입니다. 검증이 나아지지 않으면 일찍 멈춥니다.',
    },
    patience: {
      label: '개선 없이 기다릴 회차',
      help: '검증이 이 횟수 동안 나아지지 않으면 학습을 멈춥니다.',
    },
    batchSize: {
      label: '한 번에 보는 사진 수',
      help: '클수록 빠르지만 GPU 메모리를 더 씁니다.',
    },
    learningRate: {
      label: '학습률',
      help: '너무 크면 불안정하고 너무 작으면 오래 걸립니다.',
    },
    inputMode: {
      label: '입력 방식',
      help: '사진을 한 장 그대로 볼지, 겹치는 조각(타일)으로 나눠 볼지 정합니다.',
    },
    featureBudget: {
      label: '정상 특징 저장량',
      help: '서버 메모리가 충분하면 양품의 특징을 더 많이 저장하여 정확도를 높입니다. 판정 시간과 메모리 사용이 늘어나므로, 판정 주기가 빠듯한 현장은 기존 저장량을 선택하십시오.',
    },
    augmentation: {
      label: '사진 변형(증강)',
      help: '밝기·대비를 조금씩 바꿔 다양하게 보입니다. 방향과 위치는 바꾸지 않습니다.',
    },
    patchSize: {
      label: '타일 크기(픽셀)',
      help: '클수록 주변을 더 보지만 작은 불량의 위치는 덜 정밀합니다.',
    },
    stride: {
      label: '타일 이동 간격(픽셀)',
      help: '작을수록 촘촘히 읽지만 느립니다. 타일 크기 이하여야 합니다.',
    },
    unfreezeBlocks: {
      label: '함께 조정할 끝 블록 수',
      help: '모델 끝부분을 함께 다듬는 정도입니다. 0이면 조정하지 않습니다.',
    },
    seed: {
      label: '무작위 시작값',
      help: '첫 학습에서 비율을 직접 정하면 이 값으로 사진을 나눕니다. 비워 두면 사진을 나눌 때는 42를 씁니다.',
    },
    splitRatios: {
      label: '학습·검증·시험 비율',
      help: '같은 부품의 사진은 함께 묶어 나누므로 실제 장수는 비율과 다를 수 있습니다. 첫 학습 뒤에는 비율을 바꿀 수 없습니다.',
    },
    classWeights: {
      label: '종류별 가중치',
      help: '클수록 그 종류를 틀리는 것을 더 크게 봅니다. 놓친 불량을 줄이려면 불량의 값을 키울 수 있습니다.',
    },
    warmStart: { label: '이어 학습한 모델', help: '' },
    trainingSeconds: { label: '학습에 걸린 시간', help: '' },
    model: { label: '모델', help: '' },
    pretrained: { label: '사전 학습 가중치', help: '' },
  } as Record<string, { label: string; help: string }>,
  /** 이상 영역 입력 방식의 선택지 옆 한 줄 설명 */
  inputModeHints: {
    auto: '사진 크기를 보고 서버가 고릅니다. 대부분 이 값을 권합니다.',
    whole: '사진 전체를 줄여 한 번에 봅니다. 불량이 사진에 비해 클 때 맞습니다.',
    tile: '원본 해상도의 조각으로 나눠 봅니다. 큰 사진의 작은 불량에 맞지만 느립니다.',
    combined: '전체와 조각을 모두 보고 큰 점수를 씁니다. 가장 느립니다.',
  } as Record<string, string>,
  splitExample:
    '예를 들어 학습 70%, 검증 15%, 시험 15%로 정할 수 있습니다. 세 칸을 모두 비우면 기본 설정을 씁니다. 사진이 30장 이상이면 시험 비율은 0보다 커야 합니다.',
  splitFixed:
    '첫 학습에서 정한 사진 분할을 유지합니다. 다른 비율을 쓰려면 새 프로젝트를 만드십시오.',
  splitLabel: ['학습', '검증', '시험'],
  splitUnit: '%',
  weightFor: (name: string) => `'${name}' 가중치`,
  backgroundWeight: '배경 픽셀 가중치',
  weightsAuto: '모두 비우면 모델의 기본 설정을 사용합니다.',
  weightAutoPlaceholder: '자동',
  maskWeightsAuto: '모두 비우면 종류별 픽셀 수로 정합니다.',
  weightsOther: '하나라도 입력하면 빈칸에 1을 씁니다.',
  weightsLoading: '학습에 사용할 종류를 확인하고 있습니다.',
  weightsFailed: '학습에 사용할 종류를 불러오지 못했습니다.',
  weightsRemoved: (names: string[]) =>
    `이번 학습에서 빠진 종류에 입력한 가중치가 있습니다. 해당 설정을 지우거나 학습할 종류를 다시 확인하십시오. (${names.join(', ')})`,
  clearRemoved: '빠진 종류의 가중치 지우기',
  errors: {
    number: '숫자를 입력하십시오.',
    integer: '정수를 입력하십시오.',
    choice: '허용값 중에서 고르십시오.',
    range: (lo: number, hi: number) => `${lo} ~ ${hi} 사이로 입력하십시오.`,
    split:
      '세 칸에 각각 0 이상의 숫자를 입력하십시오. 사진이 30장 미만이고 시험 사진을 두지 않으려면 시험에 0을 입력하십시오.',
    splitSum: '학습·검증 비율은 0보다 크고 세 비율의 합은 100이어야 합니다.',
  },
  fixErrors: '표시된 칸을 고친 뒤 시작하십시오.',
  /* 시작 */
  startAdvanced: '이 설정으로 학습',
  startAdvancedSummary: (n: number) => `고친 설정 ${num(n)}개로 학습합니다.`,
  startAdvancedDefault: '고친 설정이 없습니다. 기본 버튼과 같은 설정으로 학습합니다.',
  resetSettings: '설정 비우기',
  refusedTitle: '서버가 이 설정으로 학습을 시작하지 않았습니다',
  refusedNote: '학습은 시작되지 않았고 설정은 그대로 남아 있습니다.',
  memoryNote:
    '시작 전 점검은 학습을 시작하지 않고 설정을 확인합니다. 예상 사용량을 계산할 수 있으면 GPU 메모리도 점검합니다.',
  retrySection: '마지막 고급 학습 설정',
  retryTitle: (stopped: boolean, at: string | null, model: string | null) =>
    [stopped ? '중지한 고급 학습' : '실패한 고급 학습', at, model].filter(Boolean).join(' · '),
  retryLead:
    '마지막 학습에 입력한 설정으로 아래 내용을 바꿀 수 있습니다. 학습은 시작하지 않습니다.',
  retryNoSettings:
    '당시 입력한 설정이 남아 있지 않습니다. 아래 설정은 이전 기록과 다를 수 있으므로 다시 확인하십시오.',
  retryCheckingModel: '이어 학습할 모델을 확인하고 있습니다.',
  retryUnavailable:
    '지금은 같은 설정을 불러올 수 없습니다. 사용할 수 있는 모델과 학습 설정을 확인하십시오.',
  retryLoaded:
    '마지막에 입력한 설정을 불러왔습니다. 입력하지 않은 값은 현재 기본값을 씁니다. 사진과 이름표를 확인한 뒤 시작하십시오.',
  retryApply: '마지막 학습 설정 불러오기',
  retryUndo: '불러오기 전으로 되돌리기',
  preflightButton: '시작 전 점검',
  preflighting: '서버가 점검하는 중…',
  preflightStarting: '학습 전 점검 중…',
  requestingStart: '학습 접수 중…',
  preflightStartNote:
    '점검 후 이 설정으로 학습을 시작합니다. GPU 메모리 예상 사용량이 한도를 넘으면 시작하지 않습니다.',
  preflightTitle: '시작 전 점검 결과',
  preflightInvalid: '이 설정으로는 학습을 시작할 수 없습니다.',
  preflightFailed: '시작 전 점검을 하지 못했습니다. 학습은 시작하지 않았습니다.',
  preflightCpu: (device: string) =>
    `이 서버는 ${device}로 학습하므로 GPU 메모리를 점검할 것이 없습니다.`,
  preflightNotEstimated:
    '이 모델은 GPU 메모리 예상 사용량을 계산하지 않습니다. 학습 중에 메모리가 부족하면 중단될 수 있습니다.',
  preflightFits: (estimated: string, available: string, limit: string) =>
    `예상대로라면 GPU 메모리에 들어갑니다. 예상 사용량은 ${estimated}, 가용 메모리는 ${available}, 한도는 ${limit}(가용 메모리의 80%)입니다. 실제 사용량은 다를 수 있습니다.`,
  preflightInsufficient: (estimated: string, available: string, limit: string) =>
    `GPU 메모리가 모자랍니다. 예상 사용량은 ${estimated}입니다. 가용 메모리 ${available}의 80%인 한도 ${limit}를 넘습니다. 한 번에 보는 사진 수나 입력 크기를 줄인 뒤 다시 점검하십시오.`,
  preflightServer: (fits: boolean, estimated: string, available: string, limit: string) =>
    `빠른 분류의 서버 메모리 예상 사용량은 ${estimated}, 가용 메모리는 ${available}, 한도는 ${limit}(가용 메모리의 80%)입니다. ${fits ? '한도 안에 들어갑니다.' : '서버 메모리가 모자랍니다. 다른 작업이 끝난 뒤 다시 점검하십시오.'}`,
  preflightDevice: (device: string) => `점검한 장치: ${device}`,
  preflightStale: '설정을 바꿨습니다. 시작 전에 다시 점검합니다.',
  /* 이어 학습 */
  continueLead:
    '이미 학습한 모델의 가중치에서 시작합니다. 종류 순서·모델 종류·입력 크기가 같아야 하며, 외부 사전 학습과 함께 쓸 수 없습니다.',
  continueNone: '이어 학습할 모델이 없습니다. 먼저 한 번 학습하십시오.',
  continueUnavailable:
    '선택한 모델은 이어 학습을 지원하지 않습니다. 이전 모델의 가중치를 사용하려면 먼저 위에서 이어 학습을 지원하는 같은 종류의 모델을 선택하십시오.',
  continueUnsupported:
    '지금까지 만든 모델은 이어 학습을 지원하지 않습니다. 다시 학습하면 처음부터 새로 만듭니다.',
  continueHidden: (n: number) =>
    `이어 학습을 지원하지 않는 모델 ${num(n)}개(빠른 분류 등)는 목록에서 뺐습니다.`,
  continuePick: '이어 학습할 모델',
  continueOff: '이어 학습하지 않음 (처음부터)',
  continueNoWeights: '이어 학습 불가: 학습 가중치가 없습니다',
  continueSelected: (name: string) => `${name}의 가중치에서 시작합니다.`,
  continueAnomaly: '정상 참조 모델은 이어 학습하지 않고 다시 적합합니다.',
  /* 모델 목록 */
  modelsLead: '기호가 같은 모델을 2~5개 선택하십시오.',
  noComparisonGroup: '기호가 같은 모델이 없습니다.',
  compareMissingGroup: '사진 구성 기록이 없는 모델이 있습니다.',
  compareMissingRecord:
    '선택한 모델에 사진 구성 기록이 없어 비교할 수 없습니다. 같은 사진과 이름표로 다시 학습하고 분할이 같은 모델끼리 비교하십시오.',
  showComparisonGroup: '‘다른 후보 숨기기’를 해제하면 같은 기호의 모델을 비교할 수 있습니다.',
  prepareComparison: '비교하려면 사진, 이름표와 분할을 그대로 두고 다시 학습하십시오.',
  modelsLoading: '모델 목록을 불러오는 중…',
  modelsFailed: '모델 목록을 불러오지 못했습니다.',
  modelsCaption: '완료한 모델',
  colActions: '관리',
  passHeld: '자동 합격 보류',
  passHeldLink: '조건 보기',
  openResult: '결과 보기',
  colOvercalls: '과검출',
  /** 모델 목록의 상태. 한 모델에 하나만 보인다. 나머지 이름은 서버의 판단(modelUse.name)을 쓴다. */
  state: {
    unreadable: '파일 읽기 불가',
    refused: '운영 모델 지정 불가',
    unchecked: '학습 확인 필요',
    none: '평가 기록 없음',
    unjudged: '사용 판단 없음',
    /** 지금의 보류를 묻지 않은 후보: 저장한 평가의 판단이다 */
    stored: (name: string) => `저장한 평가 · ${name}`,
  },
  evaluatedOn: (split: 'val' | 'test' | 'again', n: number) =>
    `${{ val: '검증', test: '시험', again: '재평가' }[split]} 사진 ${num(n)}장으로 평가`,
  evaluationTitle: '평가',
  metricNoteTitle: '표의 숫자를 세는 방법',
  colPick: '비교',
  /** 좁은 화면의 모델 카드: 비교 선택 */
  pickForCompare: '비교에 넣기',
  colModel: '모델',
  colMade: '만든 때',
  colSplit: '사진 구성 기호',
  colState: '상태',
  colMetrics: '기록된 평가',
  candidateTag: '후보',
  candidateTagNote:
    '자동 학습 또는 후보 시험으로 만든 모델입니다. 기록된 평가에서 검증 및 시험 결과를 구별하십시오.',
  hideCandidates: '다른 후보 숨기기',
  previousOperating: '직전 운영 모델',
  keepSelected:
    '운영 모델과 자동 학습에서 선택한 모델, 직전 운영 모델, 비교에 넣은 모델은 남습니다.',
  candidatesHidden: (n: number) => `후보 모델 ${num(n)}개를 숨겼습니다.`,
  metricUnmeasured: '놓친 불량 미측정',
  metricSorting: '학습 당시 종류 분류',
  earlierMetric: '이전 평가',
  earlierFiles: '평가 당시와 같은 모델 파일인지 확인할 수 없습니다.',
  metricVal: (n: number) => `검증 ${num(n)}장`,
  metricTest: (n: number) => `시험 ${num(n)}장`,
  metricCorrect: (n: number) => `정답 ${num(n)}장`,
  metricWrong: (n: number) => `오분류 ${num(n)}장`,
  metricMissed: (n: number) => `놓친 불량 ${num(n)}장`,
  metricNotRecomputed: (n: number) =>
    `저장된 기록(사진 ${num(n)}장을 대조하지 못해 다시 계산하지 못함)`,
  metricFalse: (n: number) => `과검출 ${num(n)}장`,
  metricFailed: (n: number) => `판정 실패 ${num(n)}장`,
  metricNote:
    '같은 사진·이름표·분할로 학습한 모델에는 같은 기호(A, B…)가 붙습니다. ‘재평가’는 표시된 시각의 사진과 이름표로 낸 시험 결과입니다. 나머지 수치는 학습 당시 사진과 이름표를 기준으로 합니다. 검증 수치는 모델을 고르는 데 쓰였습니다. 재검은 모델이 확신하지 못한 사진입니다.',
  renameOpen: '이름·메모 바꾸기',
  renameTitle: '이름과 메모',
  renameName: '이름',
  renameNote: '메모',
  renameHelp: '이름은 120자, 메모는 2,000자까지입니다. 비우면 지웁니다.',
  renameSave: '저장',
  renameSaving: '저장하는 중…',
  renameSaved: '이름과 메모를 저장했습니다.',
  renameDraft: '이름·메모 저장 전',
  renameChanged: (label: string) =>
    `다른 곳에서 ${josa(label, '을/를')} 수정했습니다. 먼저 저장된 값을 확인하십시오.`,
  renameCurrent: '먼저 저장된 값',
  renameBlank: '비어 있음',
  renameAccept: '저장된 값 사용',
  renameKeep: '작성한 값으로 계속 편집',
  renameFailed: '이름과 메모를 저장하지 못했습니다.',
  renameCancel: '닫기',
  deleteNote:
    '모델 삭제는 제공하지 않습니다. 운영 모델, 후보 시험의 기록, 이미 시작한 검사와 패키지, 이어 학습이 모델을 참조하므로 서버가 참조 관계를 먼저 정해야 합니다. 쓰지 않는 모델은 이름이나 메모로 표시해 두십시오.',
  modelAria: (name: string) => `${name} 비교에 넣기`,
  modelUnknown: '종류 기록 없음',
  /** 레시피를 모를 때의 일반 이름 (서버의 기본 이름과 같다) */
  modelGeneric: '학습 모델',
  /** 이름을 알 수 없는 모델을 부르는 말 */
  modelByNumber: (n: string) => `모델 ${n}`,
  /** 이름 옆의 짧은 모델 번호 (보고서·CSV의 "모델 번호"와 같다) */
  modelNumber: (n: string) => `번호 ${n}`,
  /** 관리자에게만 보이는 지원 문의용 접힘 */
  supportIds: '지원 문의용 정보',
  supportModelId: '모델 식별자',
  supportRecipe: '레시피 식별자',
  supportPreviousId: '이전 모델 식별자',
  speedWord: { fast: '빠르게', normal: '보통', precise: '꼼꼼하게' } as Record<string, string>,
  splitGroup: (letter: string) => `묶음 ${letter}`,
  splitUnknown: '묶음 기록 없음',
  latest: '최근 학습',
  canContinue: '이어 학습 가능',
  showSettings: '평가·설정 보기',
  hideSettings: '평가·설정 접기',
  settingsLoading: '기록을 불러오는 중…',
  settingsFailed: '기록을 불러오지 못했습니다.',
  settingsUnknown: '이 모델에는 학습 설정 기록이 없어 알 수 없습니다.',
  recordedTitle: '기록된 학습 설정',
  /** 모델 기록이 알려 준 학습 방식과 걸린 시간 (서버가 기록한 값만) */
  engineFast:
    '빠른 분류: 미리 학습한 특징은 그대로 두고 두 종류를 구분하는 마지막 단계만 학습했습니다. 이어 학습은 하지 않으며, 결과와 재검 사진에 모델이 본 곳을 표시합니다.',
  trainedIn: (text: string) => `학습에 걸린 시간 ${text}`,
  recordedNone: '지정하지 않음',
  recordedSource: '학습 때 서버가 기록한 값입니다.',
  recordedRecipe: '서버 권장 설정',
  recordedClass: (name: string) => `'${name}'`,
  recordedApprox: (n: number) => `약 ${n}`,
  backgroundPixels: '배경 픽셀',
  weightsExact: '가중치 원래 값 보기',
  weightNamesMissing: (values: string) => `종류 이름 기록 없음 · 첫째 값부터 ${values}`,
  tilesDisabled: '사용 안 함',
  splitCounts: (train: number, val: number, test: number) =>
    `사진 분할: 학습 ${num(train)}장 · 검증 ${num(val)}장 · 시험 ${num(test)}장`,
  splitCountsUnknown: '사진 분할 기록 없음',
  compare: '선택한 모델 비교',
  compareLatest: '운영 모델과 최근 학습 모델을 선택했습니다.',
  compareRemoved: (n: number) => `비교할 수 없게 된 모델 ${num(n)}개를 선택에서 제외했습니다.`,
  compareSelected: (n: number) => `모델 ${num(n)}개 선택`,
  compareClear: '선택 해제',
  compareOneMore: '같은 기호의 모델을 하나 더 선택하십시오.',
  compareNoPartner: '선택한 모델과 같은 기호로 비교할 모델이 없습니다.',
  comparePick: '비교할 모델을 2~5개 고르십시오. 같은 기호끼리만 비교할 수 있습니다.',
  compareDifferent: '기호가 다른 모델은 함께 비교할 수 없습니다.',
  comparing: '비교하는 중…',
  compareSlow:
    '모델마다 사진을 판정해 세는 중입니다. 분할·정상 참조 모델은 따로 둔 시험 결과를 먼저 계산하므로 몇 분 걸릴 수 있습니다.',
  /* 후보 시험 */
  searchLead: (sorting: boolean) =>
    `후보를 차례로 학습하고 검증 사진에서 ${sorting ? '오분류가' : '놓친 불량이'} 가장 적은 후보를 고릅니다. 브라우저를 닫아도 학습은 계속됩니다. 다시 열면 진행 상황을 볼 수 있습니다.`,
  budgetTitle: '시작하기 전에: 학습 횟수',
  budget: (runs: number) =>
    `후보 ${num(runs)}개를 차례로 학습합니다. 학습 시간이 후보 수만큼 듭니다.`,
  budgetPer: (seconds: number, runs: number) =>
    `한 번에 약 ${durationText(seconds)}씩 걸린다면 전체 예상 시간은 약 ${durationText(seconds * runs)}입니다. 후보마다 달라질 수 있습니다.`,
  budgetTotal: (seconds: number) =>
    `후보마다 같은 조건으로 끝난 학습 기록으로 어림하면 모두 약 ${durationText(seconds)}입니다.`,
  budgetEstimating: '후보별 걸리는 시간을 서버에서 어림하는 중입니다…',
  budgetFailed: '후보별 예상 시간을 확인하지 못했습니다.',
  budgetRetry: '예상 시간 다시 확인',
  budgetPartial: '일부 후보는 같은 조건으로 끝난 학습 기록이 없어 총 시간을 어림하지 않습니다.',
  budgetUnknown:
    '걸리는 시간을 미리 알 수 없습니다. 한 번 학습한 시간에 후보 수를 곱해 어림하십시오.',
  budgetBlocked:
    '시험이나 학습이 진행 중이면 시작할 수 없습니다. 끝나거나 중지된 뒤 다시 시도하십시오.',
  maxRuns: '학습 횟수(예산)',
  maxRunsValue: (n: number) => `${num(n)}회`,
  candidateMode: '후보',
  candidateAuto: '서버가 고름 (모델·입력 크기 조합)',
  candidateManual: '직접 지정',
  recoverChoices:
    '직전 시험의 모델과 입력 크기를 불러왔습니다. 설정을 확인한 뒤 시험을 시작하십시오.',
  chooseAgain: '직전 시험의 설정을 모두 불러올 수 없습니다. 아래에서 후보를 다시 지정하십시오.',
  candidateAutoNote:
    '직접 정하지 않으면 서버가 모델과 입력 크기 조합에서 앞의 후보를 예산만큼 고릅니다.',
  candidateRow: (n: number) => `후보 ${n}`,
  candidateModel: '모델',
  candidateSize: '입력 크기',
  candidateAdd: '후보 추가',
  candidateRemove: '후보 빼기',
  candidateRule: '후보 2~4개를 지정하십시오. 모든 후보에 같은 학습·검증·시험 사진 묶음을 씁니다.',
  candidateRepeat: '같은 모델과 입력 크기를 여러 번 지정했습니다. 각 후보를 따로 학습합니다.',
  candidateChanged: '서버에서 학습 설정이 바뀌었습니다. 모델과 입력 크기를 다시 고르십시오.',
  candidateDefaultSize: (n: number) => `기본값 (${num(n)}픽셀)`,
  searchStart: '후보 시험 시작',
  searchStarting: '시작하는 중…',
  searchFailed: '후보 시험을 시작하지 못했습니다.',
  searchRefused: '서버가 고르는 후보로는 시작할 수 없습니다.',
  searchRunning: '후보 시험 진행 중',
  searchStopping: '후보 시험을 중지하는 중',
  searchDone: '후보 시험을 마쳤습니다',
  previousTraining: (photos: number | null) =>
    photos == null ? '이전 학습' : `이전 학습 · 사진 ${num(photos)}장`,
  automaticDone: '학습을 마쳤습니다',
  candidateBaseline: '기본 설정',
  candidateSynthesis: (target?: string | null) =>
    target ? `불량 사진 합성 (${target})` : '불량 사진 합성',
  searchStopped: '후보 시험을 중지했습니다',
  searchFailedTitle: '후보 시험이 중단되었습니다',
  searchRuns: (runs: number, max: number) => `후보 ${num(max)}개 중 ${num(runs)}개 학습 시작`,
  searchCompleted: (completed: number, total: number) =>
    `후보 ${num(total)}개 중 ${num(completed)}개 학습 완료`,
  searchProgressAria: '후보 시험 진행',
  searchCancel: '후보 시험 중지',
  searchCancelling: '중지하는 중…',
  searchCancelTitle: '후보 시험을 중지하시겠습니까?',
  searchCancelBody:
    '대기 중인 후보는 취소하고, 학습 중인 후보에는 학습 중지를 요청합니다. 이미 끝난 후보의 결과는 남습니다.',
  searchKeep: '계속 진행',
  searchStopConfirm: '중지',
  searchCancelFailed: '중지를 요청하지 못했습니다.',
  searchLoadFailed: '후보 시험의 진행을 불러오지 못했습니다. 잠시 후 다시 시도합니다.',
  searchRecovered: '이전에 시작한 후보 시험입니다.',
  searchNone: '아직 후보 시험을 하지 않았습니다.',
  candidateState: {
    queued: '대기',
    training: '학습 중',
    done: '완료',
    failed: '실패',
    cancelled: '취소됨',
  } as Record<string, string>,
  candidateProgress: (epoch: number, epochs: number) => `${num(epoch)} / ${num(epochs)}회차 완료`,
  candidateStage: {
    waiting: '대기열에서 기다리는 중',
    preparing: '학습을 준비하는 중',
    training: '학습하는 중',
    finishing: '모델 검증·저장 중',
    stopping: '중지하는 중',
    stopped: '중지됨',
    done: '끝남',
    failed: '실패',
  } as Record<string, string>,
  candidateStopping: '서버가 학습 종료를 확인하는 중입니다.',
  candidateValidation: (
    missed: number | null,
    rejects: number | null,
    /** domain/reviewCount의 구절 */
    review: string,
    wrong: number | null,
    classification: boolean,
  ) =>
    missed === null
      ? `검증: 오분류 ${wrong == null ? '미측정' : `${num(wrong)}장`} · ${review}`
      : `검증: ${classification ? '불량을 양품으로 오분류' : '놓친 불량'} ${num(missed)}장 · 과검출 ${rejects == null ? '미측정' : `${num(rejects)}장`} · ${review}`,
  candidateBasis: (total?: number | null, classification = false) =>
    classification
      ? `${total != null ? `검증 사진 ${num(total)}장 기준입니다. ` : ''}후보를 고를 때는 불량을 양품으로 오분류한 사진을 모두 셉니다. 확신도가 낮아 재검으로 보낸 사진도 포함합니다. 과검출은 불합격으로 보낸 양품입니다.`
      : `${total != null ? `검증 사진 ${num(total)}장 기준입니다. ` : '단위는 사진 장수입니다. '}놓친 불량은 합격 후보가 된 불량이고, 과검출은 불합격으로 보낸 양품입니다. 자동 합격 보류 중에는 같은 사진을 놓친 불량과 재검에 함께 셀 수 있습니다.`,
  validationNote:
    '이 숫자는 검증 사진으로 구한 것이며 후보를 고르는 데 쓰입니다. 실제 성능은 시험 사진으로 따로 확인하십시오.',
  selected: '검증에서 고른 후보',
  soleResult: '결과로 남은 후보',
  noComparison:
    '비교할 다른 후보가 없어 후보 간 성능 차이는 알 수 없습니다. 실제 성능은 시험 사진으로 따로 확인하십시오.',
  sortingBasis: (total?: number | null) =>
    (total != null ? `검증 사진 ${num(total)}장 기준입니다. ` : '') +
    '오분류는 예측한 종류가 이름표와 다른 사진 수입니다.',
  earlierInspection:
    '학습 당시 양품/불량 분류로 검증한 기록입니다. 현재 종류 분류에서는 합격·불합격을 판정하지 않습니다.',
  earlierSorting:
    '학습 당시 종류 분류로 검증한 기록입니다. 현재 양품/불량 분류의 성능은 다시 확인하십시오.',
  mixedValidation: '후보별 검증 지표가 달라 선택 기준을 확인할 수 없습니다.',
  rankingGood: (n: number) => `재검·불합격으로 보낸 양품 ${num(n)}장`,
  rankingWrong: (n: number) => `오분류 ${num(n)}장`,
  rankingHits: (n: number) => `찾은 불량 위치 ${num(n)}곳`,
  rankingLocalization: (ok: boolean) => `불량 위치를 찾은 비율 ${ok ? '10% 초과' : '10% 이하'}`,
  automaticSorting:
    '같은 검증 사진에서 오분류가 가장 적은 후보를 고릅니다. 기본 설정과 같으면 기본 설정을 유지합니다.',
  automaticSelection: (classification: boolean, located: boolean) =>
    `기본 설정과 같은 검증 사진에서 ${classification ? '불량을 양품으로 오분류한 사진이나' : '놓친 불량이나'} 재검·불합격으로 보낸 양품이 늘어난 후보를 제외합니다.${classification ? ' 오분류가 늘어난 후보도 제외합니다.' : ''}${located ? ' 찾은 불량 위치가 줄어든 후보도 제외합니다.' : ''}`,
  selectedSorting: '오분류가 가장 적은 후보를 고릅니다. 같으면 재검이 적은 후보를 고릅니다.',
  singleBaseline: {
    from_nothing:
      '사전 학습 파일 없이 처음부터 학습할 때는 설정이 하나여서 비교 없이 한 번 학습했습니다.',
    others_from_nothing:
      '이 서버에서는 비교할 다른 후보를 사전 학습 파일로 시작할 수 없어 기본 설정으로 한 번 학습했습니다.',
    other: '후보를 비교할 조건이 갖춰지지 않아 기본 설정으로 한 번 학습했습니다.',
  },
  selectedNote: (classification: boolean) =>
    `${classification ? '불량을 양품으로 오분류한 사진이' : '놓친 불량이'} 가장 적은 후보를 고릅니다. 같으면 재검과 과검출을 합한 수가 적은 후보를 고릅니다. 시험 사진은 순위에 쓰지 않았습니다.`,
  selectedNone: '고를 수 있는 후보가 없습니다.',
  candidateFailedReason: '실패 이유',
  compareThese: '완료한 후보 비교',
  /* 비교 */
  compareTitle: '모델 비교',
  compareClose: '비교 닫기',
  compareFailed: '비교하지 못했습니다.',
  compareSplitVal: (n: number) =>
    `검증 사진 ${num(n)}장으로 고른 모델은 실제보다 성능이 좋아 보일 수 있습니다.`,
  compareSplitTest: (n: number) => `시험 사진 ${num(n)}장을 사용했습니다.`,
  comparePolicy: '이 시험 사진은 자동 합격 보류를 결정하는 데도 쓰였습니다.',
  compareAfterChoice:
    '이 비교를 보고 사용할 모델을 고르면, 이 시험 사진은 그 모델의 독립적인 최종 성능 근거로 다시 쓸 수 없습니다.',
  compareCaption: '모델별 비교',
  compareNotes: '비교 기준과 세는 방법',
  /** 비교의 결론 한 문장. 장수는 모두 서버가 센 값이다. */
  conclusionNone: '같은 정답으로 비교할 수 없어 어느 모델이 나은지 판단할 수 없습니다.',
  conclusionUnmeasured: (sorting: boolean) =>
    `${sorting ? '오분류를' : '놓친 불량을'} 측정하지 않은 모델이 있어 어느 모델이 나은지 판단할 수 없습니다.`,
  conclusionNoneUsable:
    '모든 모델이 양품을 모두 불량으로 보았습니다. 검사에 쓸 수 있는 모델이 없습니다.',
  conclusionOnly: (name: string) =>
    `‘${name}’만 양품을 구분합니다. 나머지 모델은 양품을 모두 불량으로 보았습니다.`,
  /** 양품을 모두 불량으로 본 모델도 같은 표에 있다. 빼고 견준 결론은 뺀 모델과 견준 범위를 말한다. */
  conclusionRange: (left: string[], compared: number) =>
    `양품을 모두 불량으로 본 ${left.map((name) => `‘${name}’`).join(', ')} 모델을 제외하고 나머지 ${num(compared)}개를 비교했습니다.`,
  /** compared: 일부만 견주었을 때 견준 모델 수. 표의 모델을 모두 견주었으면 null */
  conclusionLeast: (
    name: string,
    n: number,
    defects: number | null,
    sorting: boolean,
    compared: number | null,
  ) =>
    `${amongModels(compared)}${sorting ? '오분류는' : '놓친 불량은'} ‘${name}’에서 ${ofDefects(n, defects)}으로 가장 적습니다.`,
  conclusionSame: (n: number, defects: number | null, sorting: boolean, compared: number | null) =>
    `${sorting ? '오분류는' : '놓친 불량은'} ${compared === null ? '모든 모델이' : `이 ${num(compared)}개 모델이 모두`} ${ofDefects(n, defects)}으로 같습니다.`,
  conclusionShared: (
    n: number,
    defects: number | null,
    sorting: boolean,
    compared: number | null,
  ) =>
    `${amongModels(compared)}${sorting ? '오분류가' : '놓친 불량이'} ${ofDefects(n, defects)}으로 가장 적은 모델이 둘 이상입니다.`,
  /** 재검을 나누지 않고 전체만 준 모델이 섞인 비교 (V50) */
  conclusionPartOnly: (n: number) =>
    `재검을 측정하지 않은 모델이 있어 재검은 측정한 ${num(n)}개 모델끼리만 비교했습니다.`,
  conclusionWholeOnly: '재검을 측정하지 않은 모델이 있어 사람이 확인할 사진 전체만 비교했습니다.',
  /** whole: 이 수가 사람이 확인할 사진 전부인가. 아니면 보류한 합격 후보를 뺀 수다 */
  conclusionWork: (name: string, n: number, all: number[], compared: number | null, whole = true) =>
    `${amongModels(compared)}${whole ? '사람이 확인할' : '모델이 확신하지 못한'} 사진은 ‘${name}’에서 ${num(n)}장으로 가장 적습니다(${all.map((v) => `${num(v)}장`).join(', ')}).`,
  conclusionSameWork: (n: number, compared: number | null, whole = true) =>
    `${whole ? '사람이 확인할' : '모델이 확신하지 못한'} 사진은 ${compared === null ? '' : `이 ${num(compared)}개 모델이 `}모두 ${num(n)}장으로 같습니다.`,
  badgeVal: '검증 사진 기준',
  badgeTest: '시험 사진 기준',
  bannerVal: '검증 사진 기준 (모델을 고르는 데 쓰인 숫자)',
  bannerTest: '학습 당시 시험 사진 기준 (모델을 고르는 데 쓰지 않은 숫자)',
  colMissed: '놓친 불량 (불량을 합격 후보로)',
  colFalse: '과검출 (양품을 불합격)',
  colReview: reviewWords.own,
  colWrong: '오분류',
  colMs: '한 장 처리',
  colSize: '크기',
  msValue: (ms: number) => `${ms.toFixed(1)}ms`,
  holdout: {
    record: (count: number, used: boolean) =>
      `별도 시험 사진 ${num(count)}장 · ${used ? '저장된 시험 성적 없음' : '시험 기록 없음'}`,
    uses: (uses: ('comparison' | 'enhancement')[]) =>
      `시험 사진 사용 · ${uses.map((use) => (use === 'comparison' ? '모델 비교' : '검사 영향 확인')).join(' · ')}`,
    afterUse: '이 결과로 모델이나 보정 방법을 골랐다면 새 사진으로 최종 성능을 확인하십시오.',
    title: '따로 둔 시험 사진을 사용하시겠습니까?',
    compare: (numbers: string[], used: boolean) =>
      `선택한 모델 중 ${num(numbers.length)}개는 목록에 ${used ? '저장된 시험 성적' : '시험 기록'}이 없습니다. 비교하면 따로 둔 시험 사진으로 ${numbers.join(', ')} 모델을 평가할 수 있습니다.`,
    designate: (count: number, used: boolean) =>
      `이 모델을 평가하기 위해 따로 둔 시험 사진 ${num(count)}장을 ${used ? '다시 ' : ''}사용했습니다.`,
    caution:
      '시험 결과를 보고 모델이나 보정 방법을 고르거나 기준값을 바꾸면 같은 사진을 독립적인 최종 성능 근거로 다시 쓸 수 없습니다.',
    cancel: '취소',
    runCompare: '시험 사진을 사용해 비교',
  },
  msNone: '이 비교의 처리 시간 기록 없음',
  otherTiming: '목록의 측정 기록 보기',
  comparisonTimed: '이 비교에서 측정',
  colPersonReview: reviewWords.all,
  countOf: (n: number) => `${num(n)}장`,
  compareOwn: (total: number) =>
    `각 수치는 모든 모델이 판정한 같은 ${num(total)}장 가운데 해당하는 사진 수입니다.`,
  diffTitle: '운영 모델과의 차이 (참고)',
  diffSame: '운영 모델과 같음',
  diffLess: (n: number) => `운영 모델보다 ${num(n)}장 적음`,
  diffMore: (n: number) => `운영 모델보다 ${num(n)}장 많음`,
  diffBaseNote:
    '작은 글자의 “운영 모델보다 …”는 운영 모델과 비교한 참고 수치입니다. 모델의 실제 개수는 큰 숫자입니다.',
  reviewMostly:
    '비교한 사진의 절반 이상을 재검으로 보낸 모델이 있습니다. 놓친 불량 수와 함께 사람이 확인해야 하는 장수도 살펴보십시오.',
  compareNoDefects: '불량 사진이 없어 놓친 불량 수를 비교할 수 없습니다. 순위를 표시하지 않습니다.',
  compareNoGood: '양품 사진이 없어 과검출 수를 비교할 수 없습니다. 순위를 표시하지 않습니다.',
  compareNoEvidence: '미측정',
  compareClassificationOrder: '오분류가 적은 순서입니다.',
  compareClassificationMiss:
    '불량을 양품으로 오분류한 사진 중 저장한 판정 기준에서 합격 후보가 된 사진만 놓친 불량으로 셉니다. 자동 합격 보류 전의 판정입니다.',
  compareClassificationHead: '불량 사진의 분류와 판정',
  compareCriterionOrder:
    '저장한 판정 기준에서 놓친 불량이 적은 순서입니다. 같으면 재검, 과검출이 적은 순서입니다.',
  compareDefects: (n: number, validation: boolean) =>
    `${validation ? '검증' : '시험'} 불량 사진 ${num(n)}장 중`,
  rowBest: '놓친 불량이 가장 적음',
  rowBestWrong: '오분류가 가장 적음',
  rowTied: '놓친 불량 공동 최소',
  rowTiedWrong: '오분류 공동 최소',
  rowTieBroken: '동률 중 재검 최소',
  rowTieBrokenWork: '동률 중 사람이 확인할 사진 최소',
  compareOrder: '놓친 불량이 적은 순서이고, 같으면 재검, 과검출이 적은 순서입니다.',
  compareDifferentSet: (totals: string) =>
    `모델마다 판정한 사진의 수나 목록이 서로 달라 숫자를 직접 견줄 수 없습니다 (${totals}). 사진이 바뀐 뒤 학습한 모델이 섞여 있을 수 있습니다.`,
  boxLimitUnscored: (n: number) =>
    `박스 수 한도 초과 ${num(n)}장 · 놓친 불량을 측정할 수 없어 순위에서 제외했습니다.`,
  compareNoHash: '모델들이 같은 사진으로 판정되었는지 확인하지 못했습니다.',
  timeNote:
    '같은 조건의 비교 기록이 있으면 다시 재지 않습니다. 저장한 판정을 그대로 쓰면 이 비교의 처리 시간 기록이 없을 수 있습니다. 모델 목록은 별도 측정값을 우선하고, 없으면 처음 비교할 때 잰 값을 표시합니다.',
} as const;

export const onePress = {
  unknownTitle: '접수 여부를 확인하지 못했습니다.',
  progressTitle: '이 창에서 요청한 학습의 접수 여부를 확인하지 못했습니다.',
  progressBody: (reason?: string) =>
    (reason ? `다시 보낸 요청은 거절되었습니다. ${reason} ` : '') +
    '현재 보이는 학습은 프로젝트에서 확인한 작업입니다. 이 창에서 요청한 작업인지는 알 수 없습니다.',
  refusedLater: (subject: string, reason: string) =>
    `다시 보낸 요청은 거절되었습니다. ${reason} 앞서 요청한 ${subject} 시작되었는지는 확인하지 못했습니다. 다시 누르면 같은 요청 번호로 확인합니다.`,
  creating: '프로젝트를 만드는 동안 입력 내용을 변경할 수 없습니다.',
  checking: (subject: string) => `${subject} 시작되었는지 확인하고 있습니다.`,
  unknown: (subject: string) =>
    `서버의 응답을 받지 못해 ${subject} 시작되었는지 확인하지 못했습니다. 연결된 뒤 다시 누르십시오. 이미 접수한 작업은 다시 만들지 않습니다.`,
};
