import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import { ZoomStage, type StageHandle, type ZoomTiles } from '../src/components/ZoomStage';
import { MenuButton } from '../src/components/MenuButton';
import { ToastProvider, useToast } from '../src/components/Toast';
import type { StageValues } from '../src/domain/stageView';
import { Button } from '../src/components/Button';
import { useSeenPass } from '../src/screens/inspection/useSeenPass';
import '../src/styles/index.css';
import '../src/styles/seen.css';

// 사진 보기를 한 장씩 확인과 같은 배치(사진 칸과 320픽셀 옆 칸)에 놓은 시험 화면.
// 화면이 쓰게 될 함수와 값(stageRef, needed, onValues)을 실제 부품으로 시험한다. 사진은 시험이 주소로 준다.

/** full: 원본 크기와 조각을 안다. no-size: 크기 요청이 실패해 미리 보기만 안다. */
type Mode = 'full' | 'no-size';

export interface Bench {
  stage: StageHandle;
  open: (index: number) => void;
  mode: (mode: Mode) => void;
  /** 원본을 주는 방법: 조각(한 장씩 확인) 또는 원본 사진 한 장(편집기) */
  way: (way: 'tiles' | 'detail') => void;
  /** 표시를 켜고 끈다: 한 장씩 확인처럼 바탕의 주소와 tiles 객체가 함께 바뀐다 */
  marks: (on: boolean) => void;
  toast: (message: string) => void;
  dialog: (open: boolean) => void;
  /** 한 장씩 확인의 도구 막대처럼 픽셀 값의 자리와 줄어 보인다는 표시를 둔다 */
  bar: (full: boolean) => void;
  /** 사진 보기를 걷거나 새로 연다 */
  mount: (on: boolean) => void;
  /** 합격을 누른다. 한 번 더 물었으면 asked, 기록했으면 recorded */
  pass: () => 'asked' | 'recorded';
  keys: string[];
  told: StageValues[];
}
declare global {
  interface Window {
    bench: Bench;
  }
}

const PHOTOS: { id: string; width: number; height: number; tileSize?: number }[] = [
  { id: 'a', width: 5000, height: 4000 },
  { id: 'b', width: 5000, height: 4000 },
  { id: 'c', width: 1600, height: 1200 },
  { id: 'd', width: 2600, height: 2000 },
  // 조각이 작아 1920×1080 창에서도 64개가 넘게 보인다
  { id: 'e', width: 5000, height: 4000, tileSize: 256 },
];
/** 모델이 표시한 자리 */
const NEEDED = { scale: 1.5, area: { x: 4000, y: 3000, w: 60, h: 40 } };

function Screen() {
  const [at, setAt] = useState(0);
  const [mode, setMode] = useState<Mode>('full');
  const [way, setWay] = useState<'tiles' | 'detail'>('tiles');
  const [marks, setMarks] = useState(false);
  const [dialog, setDialog] = useState(false);
  const [mounted, setMounted] = useState(true);
  const [bar, setBar] = useState(false);
  const stage = useRef<StageHandle>(null);
  const toast = useToast();
  // 한 장씩 확인처럼 합격을 두 번에 받는다. 판정의 사유가 있는 합격이라 맞춤에서도 묻는다.
  const [armed, setArmed] = useState(false);
  const disarm = useCallback(() => setArmed(false), []);
  const source = useMemo(() => ({ stage, smallest: null, overlay: false }), []);
  const { press } = useSeenPass(source, armed, disarm);
  const pass = useRef<Bench['pass']>(() => 'asked');
  pass.current = () => {
    const { ask } = press(true, true);
    setArmed(ask);
    return ask ? 'asked' : 'recorded';
  };
  const photo = PHOTOS[at]!;
  const base = `/bench/${photo.id}/base.svg${marks ? '?marks=1' : ''}`;
  const tiles = useMemo<ZoomTiles>(
    () => ({
      grid: {
        width: photo.width,
        height: photo.height,
        tileSize: photo.tileSize ?? 1024,
        maxLevel: 3,
      },
      url: (t) =>
        `/bench/${photo.id}/tile-${t.level}-${t.col}-${t.row}.svg?w=${t.w}&h=${t.h}${marks ? '&marks=1' : ''}`,
    }),
    [photo, marks],
  );
  useEffect(() => {
    window.bench = {
      ...window.bench,
      get stage() {
        return stage.current!;
      },
      open: setAt,
      mode: setMode,
      way: setWay,
      marks: setMarks,
      toast: (message) => toast(message),
      dialog: setDialog,
      bar: setBar,
      mount: setMounted,
      pass: () => pass.current(),
      keys: window.bench?.keys ?? [],
      told: window.bench?.told ?? [],
    };
  }, [toast]);
  // 확인 화면처럼: 입력 칸에서 누른 키는 받지 않는다
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement) return;
      window.bench.keys.push(e.key);
      if (e.key === ']' || e.key === 'ArrowRight') setAt((n) => Math.min(PHOTOS.length - 1, n + 1));
      if (e.key === '[' || e.key === 'ArrowLeft') setAt((n) => Math.max(0, n - 1));
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
  return (
    <div className="review" data-waiting={armed} style={{ padding: '120px 24px 16px' }}>
      <div style={{ position: 'absolute', top: 80, left: 400 }}>
        <MenuButton
          label="시험 메뉴"
          items={[1, 2, 3, 4, 5, 6].map((n) => ({
            id: String(n),
            label: `메뉴 항목 ${n}`,
            onSelect: () => {},
          }))}
        />
      </div>
      <div className="review-grid">
        <div className="review-image" style={{ height: 'calc(100vh - 136px)' }}>
          {mounted && (
            <ZoomStage
              fill
              stageRef={stage}
              needed={NEEDED}
              onValues={(v) => window.bench.told.push(v)}
              image={mode === 'full' ? { width: photo.width, height: photo.height } : null}
              src={base}
              baseLongSide={2048}
              tiles={mode === 'full' && way === 'tiles' ? tiles : null}
              detailSrc={
                mode === 'full' && way === 'detail' ? `/bench/${photo.id}/full.svg` : undefined
              }
              alt={photo.id}
              name={photo.id}
              resetKey={photo.id}
              adjustScope="bench"
              pixels={bar ? { key: photo.id, read: () => new Promise(() => {}) } : null}
              toolbarEnd={
                bar && (
                  <Button size="sm" variant="ghost" className="sight-mark">
                    100%로 확대 <kbd>G</kbd>
                  </Button>
                )
              }
            />
          )}
        </div>
        <div className="review-side">
          <div style={{ height: 120 }} />
          <div className="row decide-buttons">
            <button type="button" className="btn decide-btn pass">
              합격
            </button>
          </div>
        </div>
      </div>
      {dialog && (
        <div role="dialog" aria-label="시험 창">
          창
        </div>
      )}
    </div>
  );
}

createRoot(document.getElementById('root')!).render(
  <MemoryRouter>
    <ToastProvider>
      <Screen />
    </ToastProvider>
  </MemoryRouter>,
);
