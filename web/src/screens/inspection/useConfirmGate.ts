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
import { keyName } from '../../domain/reviewKeys';
import type { PassButton } from '../../domain/reviewOpinion';
import type { SeenSource } from './useSeenPass';
import {
  ConfirmGate,
  LastAct,
  MIN_DWELL_MS,
  keepsEarly,
  type ConfirmToken,
  type Gate,
  type Press,
} from './confirmGate';

/** 이 창의 마지막 기록. 화면과 사진이 바뀌어도 이어지므로 문(ConfirmGate)마다 두지 않고 창에 하나만 둔다. */
const lastAct = new LastAct();
if (typeof window !== 'undefined') {
  const on = <K extends keyof WindowEventMap>(type: K, run: (e: WindowEventMap[K]) => void) =>
    window.addEventListener(type, run, { capture: true, passive: true });
  on('pointerdown', (e) => lastAct.down(e.pointerType, e.clientX, e.clientY));
  on('pointermove', (e) => lastAct.move(e.pointerType, e.clientX, e.clientY));
  on('keydown', () => lastAct.key());
  on('click', (e) => lastAct.click(e.detail));
}

/**
 * 누른 단추의 일(act)을 기록으로 보냈거나 되돌렸다. 보내는 순간에 부른다. 한 번 더 누르기를 기다리게 한 첫 누름에서는
 * 부르지 않는다. act는 판정(OK·NG), 종류(kindAct), 단추의 이름(closure·undo·dispute …)이고 문에 말한 것과 같아야 한다.
 */
export const acted = (act: string) => lastAct.acted(act);

/** 종류를 고르는 단추의 일. 종류의 이름이 다른 단추의 이름과 같아도 섞이지 않는다. */
export const kindAct = (kind: string) => 'kind:' + kind;

/** 받지 않았다는 안내가 보이는 동안 (PlaceNote) */
export const placeNoteShown = (on: boolean) => lastAct.shown(on);

/** 가려졌는지 다시 살피는 간격. 다른 창이 사진을 덮는 일은 브라우저가 알려 주지 않는다. */
export const COVER_CHECK_MS = 150;
/** 사진 칸의 가로와 세로에 고르게 놓는 점의 수. 바깥 점은 칸의 네 변에 닿는다. */
const GRID = 5;
/** 변에서 들여 놓는 거리(px): 사진 칸의 둥근 모서리는 칸의 일부로 잡히지 않는다. */
const EDGE = 6;

/**
 * 사진 칸이 화면에 얼마나 보이는가. 칸에 놓은 25점 가운데 하나라도 보이면 'part', 모두 보이고 칸이 화면을 벗어나지
 * 않으면 'whole', 하나도 보이지 않으면 'none'이다. 확대한 사진도 같은 칸으로 본다: 칸 안에서 옮겨 보는 자리는
 * 다 보여야 한다. 사진 위에 겹친 표시와 도구는 사진 칸의 일부이므로 가린 것으로 보지 않는다.
 */
export function photoInView(element: Element): 'none' | 'part' | 'whole' {
  const box = element.getBoundingClientRect();
  if (box.width <= 2 * EDGE || box.height <= 2 * EDGE) return 'none';
  // 두 손가락으로 화면을 확대하면 그 안에 든 자리만 보인다.
  const v = window.visualViewport;
  const left = v?.offsetLeft ?? 0;
  const top = v?.offsetTop ?? 0;
  const right = left + (v?.width ?? window.innerWidth);
  const bottom = top + (v?.height ?? window.innerHeight);
  let seen = 0;
  for (let i = 0; i < GRID; i++)
    for (let j = 0; j < GRID; j++) {
      const x = box.left + EDGE + ((box.width - 2 * EDGE) * i) / (GRID - 1);
      const y = box.top + EDGE + ((box.height - 2 * EDGE) * j) / (GRID - 1);
      if (x < left || y < top || x >= right || y >= bottom) continue;
      if (element.contains(document.elementFromPoint(x, y))) seen++;
    }
  if (seen === 0) return 'none';
  // 배율에 따라 생기는 1픽셀 안쪽의 어긋남은 벗어난 것으로 보지 않는다.
  const inside =
    box.left >= left - 1 &&
    box.top >= top - 1 &&
    box.right <= right + 1 &&
    box.bottom <= bottom + 1;
  return inside && seen === GRID ** 2 ? 'whole' : 'part';
}

/** 단추의 누름은 그 단추의 일(acted와 같은 이름)을 늘 말한다. */
export interface PointedPress extends Press {
  act: string;
}

/**
 * 한 장씩 확인 화면의 확정 입력 보호를 화면 수명에 잇는다.
 * photo는 지금 다 그려진 사진의 식별이다(사진이 아직 열리지 않았으면 null).
 * 사진이 그려진 뒤 두 번의 화면 갱신(그려진 화면이 실제로 표시된 뒤)부터 시간을 재고,
 * 탭이 가려지거나 사진이 보이지 않으면 멈췄다가 다시 보일 때 처음부터 잰다.
 *
 * 합격은 사진 칸 전체가 보여야 받는다. 불합격은 사진이 일부만 보여도 받는다: 불량을 본 사람을 막지 않는다.
 * 누름이 불합격인지 말하지 않은 곳은 모두 합격의 조건을 따른다. rejectKey는 이 화면에서 늘 불합격인 키다.
 */
export function useConfirmGate(photo: string | null, dwellMs?: number | null, rejectKey?: string) {
  const gate = useRef<ConfirmGate | null>(null);
  gate.current ??= new ConfirmGate(dwellMs ?? undefined);
  const g = gate.current;
  g.setDwell(dwellMs);
  /** 사진을 보기 전에 눌러 받지 않은 입력이 있었다 (안내 한 줄) */
  const [early, setEarly] = useState(false);
  /** 다 그려진 사진의 일부가 화면 밖에 있거나 다른 창에 가려져 합격을 받지 않는다 (안내 한 줄) */
  const [covered, setCovered] = useState(false);
  /** 너무 일러 받지 않은 누름의 수. 안내가 이미 떠 있어도 누름마다 다시 말할 수 있게 센다. */
  const [earlyPresses, setEarlyPresses] = useState(0);
  /** 방금 기록한 자리에서 다른 단추를 눌러 받지 않았다: 누른 포인터의 종류 (안내 한 줄, PlaceNote) */
  const [refused, setRefused] = useState<'mouse' | 'touch' | null>(null);
  /** 0.4초(정한 시간)를 채워 합격을 받을 수 있는 사진. 합격 단추는 이때부터 켜진다. */
  const [ready, setReady] = useState<string | null>(null);
  /** 같은 시간을 채워 불합격을 받을 수 있는 사진 (일부만 보여도 된다) */
  const [rejectReady, setRejectReady] = useState<string | null>(null);
  /** 마우스·터치로 누르기 시작한 순간에 받은 입력 (클릭이 끝날 때 쓴다) */
  const viewport = useRef<HTMLDivElement>(null);
  const pointed = useRef<ConfirmToken | null>(null);
  /** 누른 순간에 사진이 아직 보이는지 바로 다시 살핀다 */
  const recheck = useRef<(() => void) | null>(null);

  // 사진이 바뀌면 그리기 전에 바로 가린다: 이전 사진에 묶인 입력이 새 사진에 닿지 않는다.
  const shownBefore = useRef<string | null>(null);
  useLayoutEffect(() => {
    g.hide();
    lastAct.turned();
    if (!keepsEarly(shownBefore.current, photo)) setEarly(false);
    shownBefore.current = photo;
    setCovered(false);
    setRefused(null);
    setReady(null);
    setRejectReady(null);
    if (photo === null) return;
    const element = viewport.current;
    if (!element) return;
    /** 두 번의 화면 갱신 뒤에 재기 시작하고, 정한 시간이 지나면 단추를 켠다 */
    const wait = (begin: () => void, done: (photo: string | null) => void) => {
      let frame = 0;
      let timer = 0;
      return {
        start: () => {
          frame = requestAnimationFrame(() => {
            frame = requestAnimationFrame(() => {
              begin();
              timer = window.setTimeout(() => done(photo), g.dwellMs);
            });
          });
        },
        stop: () => {
          cancelAnimationFrame(frame);
          window.clearTimeout(timer);
          done(null);
        },
      };
    };
    const any = wait(() => g.show(photo, false), setRejectReady);
    const all = wait(() => g.whole(true), setReady);
    let part = false;
    let whole = false;
    const hide = () => {
      any.stop();
      all.stop();
      g.hide();
      pointed.current = null;
    };
    // 보이기 시작하면 처음부터 재고, 보이는 동안에는 잰 시간을 유지한다.
    const update = () => {
      const now = document.visibilityState === 'visible' ? photoInView(element) : 'none';
      setCovered(now !== 'whole');
      if ((now !== 'none') !== part) {
        part = !part;
        whole = false;
        hide();
        // 사진의 표시(show)를 먼저 알린 뒤에 전체가 보인 때를 잰다.
        if (part) any.start();
      }
      if ((now === 'whole') !== whole) {
        whole = !whole;
        all.stop();
        g.whole(false);
        if (whole) all.start();
      }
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
    // 사진 전체가 보이는데 '일부'로 거절된 누름은 전체를 재기 시작하기 전의 누름이다: 너무 이른 누름으로 말한다.
    const early =
      !result.ok &&
      (result.reason === 'early' ||
        result.reason === 'hidden' ||
        (result.reason === 'part' &&
          viewport.current !== null &&
          photoInView(viewport.current) === 'whole'));
    if (early) {
      setEarly(true);
      setEarlyPresses((n) => n + 1);
    }
    if (result.ok) setEarly(false);
    return result.ok ? result.token : null;
  }, []);
  /**
   * 지금의 누름을 이 단추의 일로 받는가. 기록하거나 되돌리는 단추는 모두 여기를 지난다: 확정 단추는 point가, 사진을 묶지
   * 않는 단추(되돌리기 등)는 화면이 직접 묻는다. 받지 않으면 안내를 띄운다.
   */
  const takes = useCallback((act: string) => {
    const by = lastAct.refuses(act);
    setRefused(by);
    return by === null;
  }, []);
  /** 확정 키를 눌렀다: 받으면 입력을 묶은 표, 아니면 null */
  const press = useCallback(
    (
      e: Pick<KeyboardEvent, 'code' | 'key' | 'shiftKey' | 'repeat'>,
      target: string,
      kind?: Press,
    ) => {
      recheck.current?.();
      const reject = kind?.reject ?? keyName(e) === rejectKey;
      const token = note(g.press(e.code || e.key, e.repeat, target, { reject }));
      if (token) setRefused(null);
      return token;
    },
    [g, note, rejectKey],
  );
  /** 마우스·터치·보조 기술로 확정 단추를 눌렀다 */
  const point = useCallback(
    (target: string, kind: PointedPress) => {
      recheck.current?.();
      return takes(kind.act) ? note(g.point(target, kind)) : null;
    },
    [g, note, takes],
  );
  /** 사진이 나온 직후라 아직 꺼져 있는 확정 단추를 눌렀다. 꺼진 단추는 click을 보내지 않으므로 단추 묶음이 알린다. */
  const tooSoon = useCallback(() => {
    setEarly(true);
    setEarlyPresses((n) => n + 1);
  }, []);
  /** 지금 사진이 합격을 받을 수 있게 되었다 (사진 칸 전체가 보인 지 정한 시간이 지났다) */
  const open = photo !== null && ready === photo;
  /** 지금 사진이 불합격을 받을 수 있게 되었다 */
  const rejectOpen = photo !== null && rejectReady === photo;
  return useMemo(
    () => ({
      gate: g,
      viewport,
      early,
      earlyPresses,
      covered,
      refused,
      open,
      rejectOpen,
      press,
      point,
      takes,
      tooSoon,
      pointed,
    }),
    [g, early, earlyPresses, covered, refused, open, rejectOpen, press, point, takes, tooSoon],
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
  /** 단추의 일(act)과, 불합격만 기록하는 단추면 reject: true */
  kind: PointedPress,
) {
  // 보호 없이 확정하는 길은 두지 않는다: 문이 없거나 사진이 아직 그려지지 않았으면 아무것도 하지 않는다.
  if (!guard || photo === null) return { onClick: () => undefined } as const;
  return {
    onPointerDown: () => {
      guard.pointed.current = guard.point(photo, kind);
    },
    onKeyDown: (e: React.KeyboardEvent) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      // 기본 동작(클릭)을 막고 확정 키와 같은 규칙으로 받는다.
      e.preventDefault();
      e.stopPropagation();
      const token = guard.press(e.nativeEvent, photo, kind);
      if (token) apply(token);
    },
    onKeyUp: (e: React.KeyboardEvent) => {
      if (e.key === ' ') e.preventDefault();
    },
    onClick: (e: React.MouseEvent) => {
      const token = e.detail > 0 ? guard.pointed.current : guard.point(photo, kind);
      guard.pointed.current = null;
      // 재확인 대기 시간이 지났어도 연속 클릭은 별도의 확인으로 받지 않는다.
      if (e.detail > 1) return;
      if (token && token.photo === photo && guard.gate.stillShown(token)) apply(token);
    },
  };
}
