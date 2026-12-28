/** 현장 시간대에 관한 문구. 어조와 용어는 messages.ts 머리의 용어집을 따른다. */
import type { ZoneProblem } from './api/generated';
import { siteZone } from './domain/siteTime';

export const siteTime = {
  title: '현장 시간대',
  /** 관리자에게만: 설정이 없거나 읽을 수 없다. 화면이 서버 시계의 시간대를 말없이 쓰지 않게 한다. */
  problem: (p: ZoneProblem) =>
    p.kind === 'unset'
      ? `현장 시간대가 정해지지 않아 서버 시계의 시간대(${p.zone})로 표시하고 있습니다. 서비스 환경 파일에 MV_TIMEZONE을 적고 서비스를 다시 시작하십시오.`
      : `현장 시간대 설정(${p.setting.length > 60 ? p.setting.slice(0, 60) + '…' : p.setting})을 읽을 수 없어 서버 시계의 시간대(${p.zone})로 표시하고 있습니다. 서비스 환경 파일의 MV_TIMEZONE을 고친 뒤 서비스를 다시 시작하십시오.`,
  /** 화면을 연 뒤에 서버의 시간대가 바뀌었다 */
  changed: (from: string, to: string) =>
    `현장 시간대가 ${from}에서 ${to}(으)로 변경되었으므로 진행 중인 작업을 저장한 뒤 화면을 새로 고치십시오.`,
  reload: '새로 고침',
  /** 서버가 시간대를 알려 주지 않았거나 이 브라우저가 그 이름을 모른다 */
  assumed: (zone: string) =>
    `현장 시간대를 확인하지 못해 이 PC의 시간대(${zone})로 표시하고 있습니다. 화면을 새로 고쳐도 같은 안내가 나오면 관리자에게 알리십시오.`,
} as const;

/** 시각 옆에 시간대를 밝히는 말 */
export const siteZoneNote = {
  short: () => `현장 시간대 · ${siteZone()}`,
  sentence: () => `표시 시각은 현장 시간대(${siteZone()})를 따릅니다.`,
} as const;
