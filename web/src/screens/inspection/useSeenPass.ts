import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react';
import { inPanel } from '../../assistant/activity';
import type { StageHandle } from '../../components/ZoomStage';
import { neededScale } from '../../domain/neededScale';
import { PassRhythm, passReasons, type PassReason } from '../../domain/passReasons';
import { writesText } from '../../domain/reviewKeys';
import type { PassButton } from '../../domain/reviewOpinion';
import { seenRecord, type SeenRecord } from '../../domain/seenRecord';
import type { OriginalNotSeen } from '../../domain/stageView';
import { passNotice } from '../../messages.seen';
import type { ConfirmToken } from './confirmGate';
import { usePendingPass } from './useConfirmGate';

/** 이 창에서 잇달아 확정한 합격. 화면과 사진이 바뀌어도 이어지므로 창에 하나만 둔다. */
const rhythm = new PassRhythm();

/** 초점을 둔 채 Enter를 누르면 스스로 일을 하는 요소 */
const PRESSABLE = 'button, a[href], input, select, summary, [role="button"]';

/** 합격을 기다리는 동안 보기가 움직였는지, 사유가 달라졌는지 살피는 간격 */
const CHECK_MS = 150;

/** 사진 보기가 있는 화면이 넘기는 것. 사진 보기가 없는 화면은 null을 넘긴다. */
export interface SeenSource {
  stage: RefObject<StageHandle | null>;
  /** 가장 작은 불량의 크기 (원본 픽셀). 모르면 null */
  smallest: number | null;
  /** 사진 위에 박스·영역이나 모델이 본 곳이 겹쳐 있다 */
  overlay: boolean;
  /** 색을 요청한 순간부터 그림이 아직 오지 않았어도 켜진 것으로 본다. */
  clearPaint?: () => void;
}

interface Asked {
  reasons: PassReason[];
  original: OriginalNotSeen;
  /** 안내에 새 사유가 더해진 횟수: 그때마다 읽을 시간을 다시 준다 */
  round: number;
}

/**
 * 합격을 누른 순간 사진 보기의 값을 읽어, 한 번 더 물을지 정한다 (사유는 domain/passReasons.ts).
 * 물은 합격은 Enter 키(confirm)나 단추의 누름으로만 기록한다. 합격 키를 다시 누른 것은 아무 일도 하지 않는다.
 * 물은 상태는 화면이 이미 가진 하나(armed)를 쓰고, 이 훅은 그 상태를 끝내는 일과 안내 문장을 맡는다:
 * 사진을 움직이거나 판정을 되돌리면(ended) 끝나고, 원본이 도착해 물을 사유가 모두 없어져도 끝난다.
 */
export function useSeenPass(
  source: SeenSource | null,
  armed: boolean,
  disarm: () => void,
  ended = false,
  /** 물은 합격을 확정하는 Enter 키를 눌렀다. 단추로만 확정하는 화면은 넘기지 않는다. */
  confirm?: (e: KeyboardEvent) => void,
) {
  const [asked, setAsked] = useState<Asked | null>(null);
  /** 화면에 낸 안내. 다시 그리기 전의 누름도 이것과 견준다. */
  const shown = useRef<Asked | null>(null);
  const tell = useCallback((next: Asked) => {
    shown.current = next;
    setAsked(next);
  }, []);
  const first = useRef<{
    judgement: boolean;
    fast: boolean;
    moves: number | null;
    at: number;
  } | null>(null);
  const latest = useRef({ source, disarm, confirm });
  latest.current = { source, disarm, confirm };

  const look = useCallback(() => {
    const now = latest.current.source;
    return now
      ? (now.stage.current?.values(neededScale(now.smallest) ?? undefined) ?? null)
      : undefined;
  }, []);

  /**
   * 사람이 사진을 움직인 일의 번호. 창이나 도구 막대가 달라져 사진이 다시 놓인 것은 들지 않는다. 사진 보기가 없으면 null이고,
   * 새로 열린 사진 보기는 앞의 것과 다른 번호를 준다: 기다리는 사이에 보기가 없어지거나 새로 열려도 기다림은 끝난다.
   */
  const moves = useCallback(() => latest.current.source?.stage.current?.moves() ?? null, []);

  /** 지금 화면에 있는 것을 확정 기록에 남길 모양으로. 사진 보기가 없으면 undefined */
  const record = useCallback(
    (pass: boolean): SeenRecord | undefined => {
      const from = latest.current.source;
      const view = look();
      if (!from || !view) return undefined;
      const told = armed ? shown.current : null;
      return seenRecord({
        view,
        pixels: from.smallest,
        overlay: from.overlay,
        pass,
        reasons: told?.reasons ?? [],
        betweenPressesMs:
          told && first.current ? Math.round(performance.now() - first.current.at) : null,
      });
    },
    [armed, look],
  );

  /**
   * 확정을 눌렀다. pass는 이 누름이 합격을 기록하는가, judgement는 판정의 사유가 있는가, token은 받은 누름이다(없으면
   * 잇달아 누른 합격으로 세지 않는다). ignored면 아무 일도 하지 않은 누름이다: 물은 합격에 합격 키를 다시 눌렀다.
   */
  const press = useCallback(
    (
      pass: boolean,
      judgement: boolean,
      token?: ConfirmToken | null,
    ): { ask: boolean; ignored?: boolean; seen?: SeenRecord } => {
      if (!pass) {
        if (token) rhythm.recorded(false, token.visibleMs);
        return { ask: false, seen: record(false) };
      }
      // 물은 뒤 아직 살피지 못한 사이에 움직였으면 처음 누른 것이다.
      const waiting = armed && first.current?.moves === moves();
      if (waiting && token && !token.confirms) return { ask: false, ignored: true };
      const view = look();
      const clear = latest.current.source?.clearPaint;
      const fast = !!token && rhythm.fast;
      const reasons = passReasons({ view, judgement, cover: !!clear, fast });
      // 말하지 않은 사유가 생겼으면 그 말을 먼저 한다.
      const told = waiting
        ? reasons.every((reason) => shown.current?.reasons.includes(reason))
        : !reasons.length;
      if (told && !clear) {
        if (token) rhythm.recorded(true, token.visibleMs, fast);
        return { ask: false, seen: record(true) };
      }
      clear?.();
      first.current = {
        judgement,
        fast,
        moves: moves(),
        at: performance.now(),
      };
      tell({
        reasons,
        original: view?.originalNotSeen ?? null,
        round: armed && shown.current ? shown.current.round + 1 : 0,
      });
      return { ask: true };
    },
    [armed, look, moves, tell, record],
  );

  useLayoutEffect(() => {
    if (armed && (ended || source?.clearPaint)) latest.current.disarm();
  }, [armed, ended, source?.clearPaint]);

  useEffect(() => {
    if (!armed) return;
    const check = () => {
      const start = first.current;
      const old = shown.current;
      if (!start || !old) return;
      const view = look();
      // 이미 벗긴 색에 대한 안내는 두 번째 누름까지 남긴다.
      const reasons = passReasons({
        view,
        judgement: start.judgement,
        fast: start.fast,
        cover: old.reasons.includes('cover'),
      });
      if (start.moves !== moves() || !reasons.length) return latest.current.disarm();
      const original = view?.originalNotSeen ?? null;
      if (old.reasons.join() === reasons.join() && old.original === original) return;
      const more = reasons.some((reason) => !old.reasons.includes(reason));
      tell({ reasons, original, round: old.round + (more ? 1 : 0) });
    };
    const timer = window.setInterval(check, CHECK_MS);
    return () => window.clearInterval(timer);
  }, [armed, look, moves, tell]);

  useEffect(() => {
    if (!armed) return;
    // 합격을 누른 때의 초점에 그대로 있으면 Enter는 물음의 답이다. 그 뒤 다른 단추로 옮겼으면 그 단추의 키다.
    const from = document.activeElement;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Enter' || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
      if (!latest.current.confirm || writesText(e.target) || inPanel(e)) return;
      if (document.querySelector('[role="alertdialog"], [role="dialog"]')) return;
      const at = document.activeElement;
      if (at !== from && at?.closest(PRESSABLE)) return;
      e.preventDefault();
      e.stopPropagation();
      latest.current.confirm(e);
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [armed]);

  const round = armed && asked ? asked.round : 0;
  // 기다리는 동안 새 사유가 더해지면 그 문장도 읽을 시간을 준다.
  const read = usePendingPass(round > 0 ? round : null);
  // 색을 직접 껐을 때도, 합격을 눌러 자동으로 껐을 때도 바탕만 보인 때부터 다시 잰다.
  const bare = usePendingPass(source?.clearPaint ? null : 0);
  const ready = read && bare;
  /** 안내 하나. judgement는 판정의 사유 문장 (그 사유가 없으면 쓰지 않는다) */
  const notice = (judgement: string | null, button: PassButton) =>
    passNotice(
      asked?.reasons ?? [],
      asked?.original ?? null,
      asked?.reasons.includes('judgement') ? judgement : null,
      button,
    );
  return { press, record, notice, ready };
}
