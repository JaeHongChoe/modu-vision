import { useLayoutEffect, useRef, type RefObject } from 'react';

/** 편집기 아래 `다음` 막대(45px)와 그 위 간격(8px), 화면 끝 여백(3px)에 남기는 높이 */
export const FOOTBAR_RESERVE = 56;

/** 사진 칸 높이 계산: 화면 높이에서 칸의 문서 위치(스크롤 0 기준)와 아래에 남길 높이를 뺀다. */
export function fitHeight(opts: {
  viewport: number;
  top: number;
  reserve: number;
  min: number;
  /** 머리글 아래 화면 높이의 이 비율보다는 작아지지 않는다 (위 내용이 길어도 사진이 너무 작아지지 않게) */
  floorRatio: number;
  header: number;
  /** 소수점 아래를 버리지 않는다: 위 내용의 높이가 소수여도 칸의 아래 끝이 화면 아래 끝에서 늘 같은 거리에 있다 */
  exact?: boolean;
}): number {
  const left = opts.viewport - opts.top - opts.reserve;
  const available = opts.exact ? Math.max(0, left) : Math.floor(left);
  const floor = Math.floor((opts.viewport - opts.header) * opts.floorRatio);
  return Math.max(opts.min, floor, available);
}

/** 지금 화면에 있는 칸을 다시 재는 함수들 */
const fitted = new Set<() => void>();

/**
 * 위 내용이 나타나거나 사라진 바로 그 그리기에서 칸을 다시 맞춘다(useLayoutEffect 안에서 부른다). 다음 프레임을 기다리면 확정
 * 단추가 한 프레임 동안 밀려났다가 돌아온다. 그 사이에 사진이 화면을 벗어난 것으로 세어져 단추가 잠기고 초점도 사라진다.
 */
export function fitNow() {
  for (const measure of fitted) measure();
}

/**
 * 작업 화면(편집기, 한 장씩 확인)의 사진 칸을 남은 화면 높이에 맞춘다. 결과는 요소의 CSS 변수 `--fit-h`(px)이고,
 * CSS가 사진 칸 높이로 쓴다. 처음 열었을 때 스크롤하지 않아도 사진과 이동 단추, 아래 막대가 한 화면에 들어오게 하는 것이
 * 목적이다. 창 크기나 위 내용이 바뀌면 다시 잰다. 위 내용이 길어 남은 높이가 너무 작으면 머리글 아래 높이의 일정 비율을
 * 지킨다(이때는 조금 스크롤해야 한다).
 *
 * 배치가 확정 단추까지 이 칸 안에 두면(workscreen.css의 `--fit-floor: 0`) 최소 높이와 비율을 쓰지 않고 남은 높이만
 * 쓴다. 최소 높이를 지키면 낮은 창에서 사진과 단추가 함께 화면 밖으로 밀리기 때문이다.
 */
export function useFitHeight(
  ref: RefObject<HTMLElement>,
  opts: { reserve: number; min?: number; floorRatio?: number },
) {
  const { reserve, min = 320, floorRatio = 0.62 } = opts;
  const watched = useRef<{ el: HTMLElement; stop: () => void } | null>(null);
  // 칸 요소가 나중에 나타나거나 바뀔 수 있으므로 그릴 때마다 요소를 확인하고, 바뀌었을 때만 다시 관찰한다.
  useLayoutEffect(() => {
    const el = ref.current;
    if (watched.current?.el === el) return;
    watched.current?.stop();
    watched.current = null;
    if (!el) return;
    let frame = 0;
    const measure = () => {
      frame = 0;
      const r = el.getBoundingClientRect();
      const top = r.top + window.scrollY;
      const header = document.querySelector('.top')?.getBoundingClientRect().height ?? 0;
      const floor = getComputedStyle(el).getPropertyValue('--fit-floor').trim() !== '0';
      const h = fitHeight({
        viewport: window.innerHeight,
        top,
        reserve,
        min: floor ? min : 0,
        floorRatio: floor ? floorRatio : 0,
        header,
        exact: !floor,
      });
      const next = `${h}px`;
      if (el.style.getPropertyValue('--fit-h') !== next) el.style.setProperty('--fit-h', next);
    };
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(measure);
    };
    measure();
    fitted.add(measure);
    window.addEventListener('resize', schedule);
    // 위 내용(안내, 업로드 막대, 사전 박스 줄)이 나타나거나 사라지면 칸의 위치가 바뀐다.
    const ro = new ResizeObserver(schedule);
    ro.observe(el.closest('main') ?? document.body);
    watched.current = {
      el,
      stop: () => {
        fitted.delete(measure);
        window.removeEventListener('resize', schedule);
        ro.disconnect();
        cancelAnimationFrame(frame);
      },
    };
  });
  useLayoutEffect(
    () => () => {
      watched.current?.stop();
      watched.current = null;
    },
    [],
  );
}
