import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import type { PassButton } from '../../domain/reviewOpinion';
import type { SeenSource } from './useSeenPass';
import { ConfirmGate, MIN_DWELL_MS, type ConfirmToken, type Gate } from './confirmGate';

/** 가려졌는지 다시 살피는 간격. 다른 창이 사진을 덮는 일은 브라우저가 알려 주지 않는다. */
const COVER_CHECK_MS = 150;
/** 사진 칸을 가로세로 이만큼 나눈 칸마다 한 점씩 본다. */
const GRID = 5;

/**
 * 사진 칸의 절반 이상이 화면 안에 있고 다른 창에 가려지지 않았는지. 화면보다 두 배 넘게 큰 사진은
 * 화면의 절반을 채우면 된다. 사진 위에 겹친 표시는 사진 칸의 일부이므로 가린 것으로 보지 않는다.
 */
export function photoInView(element: Element): boolean {
  const box = element.getBoundingClientRect();
  if (box.width <= 0 || box.height <= 0) return false;
  let seen = 0;
  for (let i = 0; i < GRID; i++)
    for (let j = 0; j < GRID; j++) {
      const x = box.left + (box.width * (i + 0.5)) / GRID;
      const y = box.top + (box.height * (j + 0.5)) / GRID;
      if (x < 0 || y < 0 || x >= window.innerWidth || y >= window.innerHeight) continue;
      if (element.contains(document.elementFromPoint(x, y))) seen++;
    }
  const screen = (window.innerWidth * window.innerHeight) / (box.width * box.height);
  return seen / GRID ** 2 >= Math.min(1, screen) / 2;
}

/**
 * 한 장씩 확인 화면의 확정 입력 보호를 화면 수명에 잇는다.
 * photo는 지금 다 그려진 사진의 식별이다(사진이 아직 열리지 않았으면 null).
 * 사진이 그려진 뒤 두 번의 화면 갱신(그려진 화면이 실제로 표시된 뒤)부터 시간을 재고,
 * 탭이 가려지거나 사진의 절반 이상이 보이지 않으면 멈췄다가 다시 보일 때 처음부터 잰다.
 */
export function useConfirmGate(photo: string | null, dwellMs?: number | null) {
  const gate = useRef<ConfirmGate | null>(null);
  gate.current ??= new ConfirmGate(dwellMs ?? undefined);
  const g = gate.current;
  g.setDwell(dwellMs);
  /** 사진을 보기 전에 눌러 받지 않은 입력이 있었다 (안내 한 줄) */
  const [early, setEarly] = useState(false);
  /** 다 그려진 사진이 화면 밖에 있거나 다른 창에 가려져 확정을 받지 않는다 (안내 한 줄) */
  const [covered, setCovered] = useState(false);
  /** 0.4초(정한 시간)를 채워 확정을 받을 수 있는 사진. 확정 단추는 이때부터 켜진다. */
  const [ready, setReady] = useState<string | null>(null);
  /** 마우스·터치로 누르기 시작한 순간에 받은 입력 (클릭이 끝날 때 쓴다) */
  const viewport = useRef<HTMLDivElement>(null);
  const pointed = useRef<ConfirmToken | null>(null);
  /** 누른 순간에 사진이 아직 보이는지 바로 다시 살핀다 */
  const recheck = useRef<(() => void) | null>(null);

  // 사진이 바뀌면 그리기 전에 바로 가린다: 이전 사진에 묶인 입력이 새 사진에 닿지 않는다.
  useLayoutEffect(() => {
    g.hide();
    setEarly(false);
    setCovered(false);
    setReady(null);
    if (photo === null) return;
    const element = viewport.current;
    if (!element) return;
    let frame = 0;
    let timer = 0;
    let visible = false;
    const hide = () => {
      cancelAnimationFrame(frame);
      window.clearTimeout(timer);
      g.hide();
      pointed.current = null;
      setReady(null);
    };
    // 보이기 시작하면 처음부터 재고, 보이는 동안에는 잰 시간을 유지한다.
    const update = () => {
      const now = document.visibilityState === 'visible' && photoInView(element);
      setCovered(!now);
      if (now === visible) return;
      visible = now;
      hide();
      if (!now) return;
      frame = requestAnimationFrame(() => {
        frame = requestAnimationFrame(() => {
          g.show(photo);
          timer = window.setTimeout(() => setReady(photo), g.dwellMs);
        });
      });
    };
    recheck.current = update;
    update();
    const poll = window.setInterval(update, COVER_CHECK_MS);
    window.addEventListener('scroll', update, true);
    window.addEventListener('resize', update);
    document.addEventListener('visibilitychange', update);
    return () => {
      recheck.current = null;
      window.clearInterval(poll);
      window.removeEventListener('scroll', update, true);
      window.removeEventListener('resize', update);
      document.removeEventListener('visibilitychange', update);
      hide();
    };
  }, [g, photo, dwellMs]);

  useEffect(() => {
    const up = (e: KeyboardEvent) => g.release(e.code || e.key);
    const blur = () => g.releaseAll();
    window.addEventListener('keyup', up, true);
    window.addEventListener('blur', blur);
    return () => {
      window.removeEventListener('keyup', up, true);
      window.removeEventListener('blur', blur);
    };
  }, [g]);

  const note = useCallback((result: Gate) => {
    if (!result.ok && (result.reason === 'early' || result.reason === 'hidden')) setEarly(true);
    else if (result.ok) setEarly(false);
    return result.ok ? result.token : null;
  }, []);
  /** 확정 키를 눌렀다: 받으면 입력을 묶은 표, 아니면 null */
  const press = useCallback(
    (e: Pick<KeyboardEvent, 'code' | 'key' | 'repeat'>, target: string) => {
      recheck.current?.();
      return note(g.press(e.code || e.key, e.repeat, target));
    },
    [g, note],
  );
  /** 마우스·터치·보조 기술로 확정 단추를 눌렀다 */
  const point = useCallback(
    (target: string) => {
      recheck.current?.();
      return note(g.point(target));
    },
    [g, note],
  );
  /** 지금 사진이 확정을 받을 수 있게 되었다 (사진이 보인 지 정한 시간이 지났다) */
  const open = photo !== null && ready === photo;
  return useMemo(
    () => ({ gate: g, viewport, early, covered, open, press, point, pointed }),
    [g, early, covered, open, press, point],
  );
}

// 합격 재확인 안내도 실제로 그려진 뒤에 별도로 0.4초를 기다린다.
// 사진 노출 시간과 불합격 입력은 그대로 유지한다.
export function usePendingPass(armed: number | null) {
  const [ready, setReady] = useState<number | null>(null);
  useLayoutEffect(() => {
    setReady(null);
    if (armed === null) return;
    let timer = 0;
    let frame = requestAnimationFrame(() => {
      frame = requestAnimationFrame(() => {
        const since = performance.now();
        const check = () => {
          const left = MIN_DWELL_MS - (performance.now() - since);
          if (left > 0) timer = window.setTimeout(check, Math.ceil(left));
          else setReady(armed);
        };
        check();
      });
    });
    return () => {
      cancelAnimationFrame(frame);
      window.clearTimeout(timer);
    };
  }, [armed]);
  return armed === null || ready === armed;
}

export type ConfirmGuard = ReturnType<typeof useConfirmGate> & {
  /** 지금 이 화면이 확정을 받을 사진 (사진이 아직 그려지지 않았으면 null) */
  photo: string | null;
  /** 이 사진의 합격을 한 번 더 눌러야 하면 그 사유 (첫 확인과 같은 조건으로 한 장씩 확인 화면이 정한다) */
  passAsks?: ((button: PassButton) => string) | null;
  /** 사진 보기의 값을 읽는 곳 (useSeenPass) */
  seen?: SeenSource | null;
};

/** 두 사람 확인처럼 한 장씩 확인 화면 안에 놓인 확정 칸도 같은 문을 쓴다. */
export const ConfirmGuardContext = createContext<ConfirmGuard | null>(null);

export const useConfirmGuard = () => useContext(ConfirmGuardContext);

/**
 * 확정 단추에 붙이는 입력 처리. 마우스·터치는 누르기 시작한 순간에, 단추에 초점을 둔 Enter·Space는 키와 같은 규칙으로,
 * 보조 기술이 보낸 누름(detail 0)은 누른 순간에 잰다. 받은 입력만 apply로 넘긴다.
 */
export function confirmButtonHandlers(
  guard: ConfirmGuard | null,
  photo: string | null,
  apply: (token: ConfirmToken) => void,
) {
  // 보호 없이 확정하는 길은 두지 않는다: 문이 없거나 사진이 아직 그려지지 않았으면 아무것도 하지 않는다.
  if (!guard || photo === null) return { onClick: () => undefined } as const;
  return {
    onPointerDown: () => {
      guard.pointed.current = guard.point(photo);
    },
    onKeyDown: (e: React.KeyboardEvent) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      // 기본 동작(클릭)을 막고 확정 키와 같은 규칙으로 받는다.
      e.preventDefault();
      e.stopPropagation();
      const token = guard.press(e.nativeEvent, photo);
      if (token) apply(token);
    },
    onKeyUp: (e: React.KeyboardEvent) => {
      if (e.key === ' ') e.preventDefault();
    },
    onClick: (e: React.MouseEvent) => {
      const token = e.detail > 0 ? guard.pointed.current : guard.point(photo);
      guard.pointed.current = null;
      // 재확인 대기 시간이 지났어도 연속 클릭은 별도의 확인으로 받지 않는다.
      if (e.detail > 1) return;
      if (token && token.photo === photo && guard.gate.stillShown(token)) apply(token);
    },
  };
}
