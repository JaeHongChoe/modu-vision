import { useEffect, useState, useSyncExternalStore } from 'react';
import { learnSiteZone, onSiteClock, setSiteZone, siteClock } from '../domain/siteTime';
import type { ServerClock } from './generated';
import { Http } from './http/client';

/**
 * 화면을 그리기 전에 현장 시간대를 정하는 곳.
 * session  로그인이 있는 팀 서버. /api/session/의 모든 응답이 머리글로 알리고 TeamSession이 그 응답을 기다린다.
 * clock    로그인이 없는 실제 백엔드. /server/clock을 읽은 뒤에 화면을 연다.
 * demo     시연 자료. 늘 Asia/Seoul이다.
 */
export const siteClockSource: 'session' | 'clock' | 'demo' =
  import.meta.env.VITE_TEAM_AUTH === '1'
    ? 'session'
    : import.meta.env.VITE_API === 'http'
      ? 'clock'
      : 'demo';

const DEMO_ZONE = 'Asia/Seoul';

export async function readServerClock(): Promise<ServerClock> {
  const clock = await new Http().json<ServerClock>('/server/clock');
  learnSiteZone(clock.timeZone);
  return clock;
}

/** 시간대가 정해졌는가. 로그인이 없는 백엔드에서만 잠시 거짓이다. 읽지 못하면 화면은 열고 그 사실을 알린다. */
export function useSiteClockReady(): boolean {
  const [ready, setReady] = useState(() => {
    if (siteClockSource === 'demo') setSiteZone(DEMO_ZONE);
    return siteClockSource !== 'clock';
  });
  useEffect(() => {
    if (ready) return;
    let active = true;
    const open = () => active && setReady(true);
    readServerClock().then(open, open);
    return () => {
      active = false;
    };
  }, [ready]);
  return ready;
}

export const useSiteClock = () => useSyncExternalStore(onSiteClock, siteClock, siteClock);
