import { num } from './domain/num';
import { inputState } from './messages.inputState';
import { durationText } from './messages.record';

/**
 * 폴더 감시가 얼마나 뒤처졌는지 알리는 문장 (서버의 watchProgress). 기다리는 사진은 아직 검사하지 않은 사진이다.
 * 합격이나 불합격으로 읽힐 말을 쓰지 않는다.
 */
export const watchProgress = {
  behindTitle: '실시간 검사가 지연되고 있습니다',
  waiting: (n: number) => `사진 ${num(n)}장은 아직 검사하지 않아 판정이 없습니다.`,
  oldest: (at: string, seconds: number | null) =>
    `가장 오래 기다린 사진은 ${at}에 처음 확인했으며 ${
      seconds === null ? '아직' : `${durationText(seconds)}째`
    } 판정을 받지 못했습니다.`,
  hold: '판정이 나올 때까지 해당 부품을 검사한 부품과 구분하여 보관하십시오.',
  pace: (received: number, finished: number) =>
    `최근 1분당 ${num(received)}장이 들어오고 ${num(finished)}장을 끝냈습니다.`,
  grows: '들어오는 사진이 더 많아 기다리는 사진이 계속 늘어납니다.',
  steady: '들어오는 수와 끝내는 수가 같아 기다리는 사진이 줄지 않습니다.',
  rest: (seconds: number) =>
    `지금 속도가 이어지면 기다리는 사진을 모두 검사하는 데 약 ${durationText(seconds)} 걸립니다.`,
  lost: (n: number) =>
    `사진 ${num(n)}장은 서버가 사본을 확보하기 전에 바뀌거나 없어져 검사하지 못했습니다. 합격으로 세지 않습니다. 해당 부품을 다시 촬영해 검사하십시오.`,
  /** 기본 방식에서만: 완성된 사진이었는지 알 수 없는 채 바뀐 파일. 유실 0장으로 읽히지 않게 따로 말한다 */
  lostUnknown: (n: number) =>
    `파일 ${num(n)}개는 확보하기 전에 내용이 바뀌었습니다. 저장 중이었는지, 다른 사진으로 덮어썼는지 서버가 알 수 없어 검사하지 못한 사진 수에 넣지 않았습니다. 촬영 장비가 지원하면 사진 도착 방식을 ‘이름 바꾸기’나 ‘완료 표시’로 바꾸십시오. 두 방식에서는 새 사진을 처음 확인할 때 사본을 확보합니다.`,
  lostValue: (lost: number, unknown: number) =>
    unknown ? `${num(lost)}장 · 알 수 없음 ${num(unknown)}개` : `${num(lost)}장`,
  /** 서버가 지우지 않고 남긴 사본. 필요 없음을 증명하지 못한 파일은 지우지 않는다 */
  keptCopies: (n: number) =>
    `어느 사진의 사본인지 확인할 수 없는 파일 ${num(n)}개를 삭제하지 않고 보관했습니다. 서버 관리자는 이 검사 폴더의 .spool에서 내용을 확인하십시오. 검사하지 못한 사진이면 해당 부품을 다시 검사하십시오.`,
  /** 판정은 했으나 감시가 결과 폴더에 넣지 못한 사진. 결과 목록에는 있다 */
  uncopied: (n: number) =>
    `판정한 사진 ${num(n)}장을 결과 폴더에 복사하지 못했습니다. 이 사진은 재검 폴더에도 없습니다. 아래 목록에서 사진 이름을 눌러 결과를 확인하십시오.`,
  uncopiedNames: (shown: number, all: number) =>
    shown < all
      ? `복사하지 못한 최근 사진 ${num(shown)}장(전체 ${num(all)}장)`
      : `복사하지 못한 사진 ${num(all)}장`,
  lostNames: (n: number) => `최근 검사하지 못한 사진 ${num(n)}장의 이름과 시각`,
  lostLink: '검사하지 못한 사진 이름 보기',
  /** 접힌 줄: 사본이 없는 사진과 판정이 없는 사진을 나누어 센다 */
  summary: (unsecured: number, unjudged: number, held = 0) =>
    unsecured + unjudged
      ? `감시 진행 · 사본 확보 전 ${num(unsecured)}장 · 판정 전 ${num(unjudged)}장${
          held ? ` · 그중 멈춘 감시 ${num(held)}장` : ''
        }`
      : '감시 진행 · 기다리는 사진 없음',
  /** 멈춘 감시가 아직 가지고 있는 사진 */
  stopped: inputState.stopped,
  stoppedTitle: '멈춘 실시간 검사에 판정하지 않은 사진이 있습니다',
  stoppedWaiting: (n: number) =>
    `사진 ${num(n)}장은 멈추기 전에 들어왔으나 아직 검사하지 않아 판정이 없습니다. 검사를 열어 중지 사유를 해결한 뒤 다시 시작하십시오.`,
  figures: '감시 진행',
  /** 폴더 이름을 모르는 감시. 검사 화면의 제목과 같은 이름이며 번호를 이름처럼 적지 않는다. */
  unnamed: '실시간 검사',
  unsecured: '발견했으나 사본을 확보하지 못함',
  unjudged: '사본을 확보했으나 판정하지 않음',
  oldestLabel: '가장 오래 기다린 사진',
  since: (at: string, seconds: number | null) =>
    seconds === null ? `${at}부터` : `${at}부터 ${durationText(seconds)}째`,
  none: '없음',
  lastLook: '폴더를 끝까지 확인한 시각',
  notLooked: '서버를 켠 뒤 아직 끝까지 확인하지 않음',
  paceLabel: '최근 1분당 장수',
  paceValue: (received: number | null, finished: number | null) =>
    `들어옴 ${received === null ? '측정 전' : `${num(received)}장`} · 끝냄 ${
      finished === null ? '측정 전' : `${num(finished)}장`
    }`,
  seen: '지금까지 폴더에 들어온 사진',
  seenUnknown: '세지 않음 (이전 버전에서 시작한 검사)',
  lostLabel: '검사하지 못함 (사진 없음)',
  photos: (n: number) => `${num(n)}장`,
  limitLabel: '지연으로 알리는 기준',
  limitValue: (seconds: number) => `사진의 대기 시간이 ${limitText(seconds)}보다 길면 알립니다.`,
  limitOther: '기준은 프로젝트 담당자와 서버 관리자만 변경할 수 있습니다.',
  limitInput: '기준 시간(분)',
  limitRange: '1분부터 1,440분(24시간)까지 입력하십시오.',
  limitSave: '기준 저장',
  limitSaved: '지연 알림 기준을 저장했습니다.',
  limitChanged: (seconds: number | null) =>
    seconds === null
      ? '다른 사람이 그사이 기준을 변경했습니다. 현재 기준을 확인하는 중입니다.'
      : `다른 사람이 그사이 기준을 변경했습니다. 현재 기준은 ${limitText(seconds)}입니다. 확인한 뒤 다시 저장하십시오.`,
  limitFailed: '기준을 저장하지 못했습니다. 잠시 후 다시 시도하십시오.',
  open: '검사 열기',
  openStatus: '운영 현황 보기',
  /** 오늘: 뒤처진 감시가 여럿이면 몇 건인지와, 아래 문장이 어느 감시의 것인지 */
  homeWhich: (count: number, name: string | null) =>
    count > 1
      ? `지연 중인 실시간 검사가 ${num(count)}건입니다. ${
          name
            ? `가장 오래 기다린 검사는 ‘${name}’입니다.`
            : '아래는 그중 가장 오래 기다린 검사의 내용입니다.'
        }`
      : name
        ? `실시간 검사 ‘${name}’에서 지연되고 있습니다.`
        : '',
} as const;

/** 기준은 정한 값 그대로 적는다: 90초를 2분이라고 하지 않는다. */
export function limitText(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  return [h && `${h}시간`, m && `${m}분`, s && `${s}초`].filter(Boolean).join(' ') || '0초';
}
