import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { exportFileName } from './download';
import {
  formatDateTime,
  formatDay,
  formatEventTime,
  formatRunName,
  formatStamp,
  formatStampSeconds,
  formatTimeOfDay,
  formatUnix,
} from './format';
import { modelTitle } from './modelNames';
import { localDayStart } from './organize';
import {
  dayText,
  learnSiteZone,
  onSiteClock,
  setSiteZone,
  siteClock,
  siteDay,
  siteFileStamp,
  siteText,
} from './siteTime';
import { wallText } from './clock';
import { session } from '../api/session';

// 세 시계가 모두 다르다: 현장 06:08(24일), 서버 21:08(23일), 브라우저 16:08(23일).
const AT = '2026-12-23T21:08:00Z';

beforeEach(() => {
  vi.stubEnv('TZ', 'America/New_York');
  expect(new Date(AT).getHours()).toBe(16);
  setSiteZone('Asia/Seoul');
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  setSiteZone('Asia/Seoul');
});

describe('현장 시간대', () => {
  it('format의 여덟 함수는 브라우저가 어디에 있든 현장의 시각을 쓴다', () => {
    expect(formatDateTime(AT)).toBe('2026-12-24 06:08');
    expect(formatStamp(AT)).toBe('2026-12-24 06:08');
    expect(formatStampSeconds(AT)).toBe('2026-12-24 06:08:00');
    expect(formatEventTime(AT)).toBe('2026-12-24 06:08:00');
    expect(formatEventTime(AT, true)).toBe('2026-12-24 06:08:00 (Asia/Seoul)');
    expect(formatUnix(Date.parse(AT) / 1000)).toBe('2026-12-24 06:08');
    expect(formatTimeOfDay(AT)).toBe('06:08');
    expect(formatRunName(AT, 'abcdef12')).toBe('2026-12-24 06:08 검사');
    expect(formatDay(new Date(AT))).toBe('2026-12-24');
    expect(formatTimeOfDay('2026-12-23T15:00:00Z')).toBe('00:00');
  });

  it('이름, 파일과 등록 날짜도 같은 날을 쓴다', () => {
    const model = { modelId: 'job_abcdef12', createdAt: Date.parse(AT) / 1000 };
    expect(modelTitle(model as Parameters<typeof modelTitle>[0])).toContain('2026-12-24 06:08');
    expect(exportFileName('외관', '검사 결과', 'csv', AT)).toBe(
      '외관_검사 결과_2026-12-24_0608.csv',
    );
    expect(siteFileStamp(new Date(AT))).toBe('2026-12-24_0608');
    // 24일을 고르면 그 사진이 들어간다. 24일은 23일 15:00Z에 시작한다.
    expect(localDayStart('2026-12-24')).toBe(Date.parse('2026-12-23T15:00:00Z') / 1000);
    expect(localDayStart('2026-12-24', 1)).toBe(Date.parse('2026-12-24T15:00:00Z') / 1000);
  });

  it('두 번 있는 시각에만 오프셋을 붙인다', () => {
    const berlin = (iso: string, seconds = false) =>
      wallText('Europe/Berlin', Date.parse(iso), seconds);
    expect(berlin('2026-10-24T23:59:59Z')).toBe('2026-10-25 01:59');
    expect(berlin('2026-10-25T00:30:00Z')).toBe('2026-10-25 02:30 (UTC+02:00)');
    expect(berlin('2026-10-25T01:30:15.250Z', true)).toBe('2026-10-25 02:30:15 (UTC+01:00)');
    expect(berlin('2026-10-25T02:00:00Z')).toBe('2026-10-25 03:00');
    // 봄에 없는 한 시간의 앞뒤에는 붙지 않는다.
    expect(berlin('2026-03-29T00:59:00Z')).toBe('2026-03-29 01:59');
    expect(berlin('2026-03-29T01:00:00Z')).toBe('2026-03-29 03:00');
    expect(wallText('Europe/London', Date.parse('2026-10-25T01:30:00Z'))).toBe(
      '2026-10-25 01:30 (UTC)',
    );
    expect(wallText('Australia/Lord_Howe', Date.parse('2026-04-04T15:10:00Z'))).toBe(
      '2026-04-05 01:40 (UTC+10:30)',
    );
    expect(wallText('UTC+05:45', Date.parse(AT))).toBe('2026-12-24 02:53');
    setSiteZone('Europe/Berlin');
    expect(formatTimeOfDay('2026-10-25T01:30:00Z')).toBe('02:30 (UTC+01:00)');
    expect(siteText(Date.parse('2026-10-25T02:00:00Z'))).toBe('2026-10-25 03:00');
  });

  it('서버가 나눈 날짜는 어느 시간대로도 옮기지 않는다', () => {
    expect(dayText('2026-12-02', { month: 'long', day: 'numeric', weekday: 'short' })).toBe(
      '12월 2일 (수)',
    );
    expect(dayText('없음', { day: 'numeric' })).toBe('없음');
  });
});

describe('서버가 알린 시간대', () => {
  it('달라진 시간대는 새로 고칠 때까지 섞지 않고 한 번 알린다', () => {
    const heard = vi.fn();
    const stop = onSiteClock(heard);
    learnSiteZone('Asia/Seoul');
    learnSiteZone(null);
    learnSiteZone('Mars/Olympus');
    expect(heard).not.toHaveBeenCalled();
    learnSiteZone('UTC');
    learnSiteZone('UTC');
    expect(heard).toHaveBeenCalledTimes(1);
    expect(siteClock()).toEqual({ zone: 'Asia/Seoul', assumed: false, changedTo: 'UTC' });
    expect(siteDay(new Date(AT))).toBe('2026-12-24');
    // 되돌아오면 안내도 거둔다.
    learnSiteZone('Asia/Seoul');
    expect(siteClock().changedTo).toBeNull();
    stop();
  });

  it('계정 서버의 모든 응답에서 읽는다. 로그인 전의 null과 거절도 같다', async () => {
    const reply = (status: number, zone: string) =>
      new Response('null', { status, headers: { 'X-Modu-Site-Zone': zone } });
    const fetched = vi.fn().mockResolvedValueOnce(reply(200, 'Asia/Tokyo'));
    vi.stubGlobal('fetch', fetched);
    await session('me?optional=1');
    expect(siteClock().changedTo).toBe('Asia/Tokyo');
    fetched.mockResolvedValueOnce(reply(422, 'UTC'));
    await expect(session('login', 'POST', {})).rejects.toThrow();
    expect(siteClock().changedTo).toBe('UTC');
  });

  it('듣기 전에 시각을 그렸으면 이 PC의 시간대이며 그 사실을 남긴다', async () => {
    vi.resetModules();
    const fresh = await import('./siteTime');
    expect(fresh.siteText(Date.parse(AT))).toBe('2026-12-23 16:08');
    expect(fresh.siteClock()).toMatchObject({ zone: 'America/New_York', assumed: true });
    fresh.learnSiteZone('Asia/Seoul');
    expect(fresh.siteClock().changedTo).toBe('Asia/Seoul');
    vi.resetModules();
    const heard = await import('./siteTime');
    heard.learnSiteZone('Asia/Seoul');
    expect(heard.siteClock()).toEqual({ zone: 'Asia/Seoul', assumed: false, changedTo: null });
  });
});
