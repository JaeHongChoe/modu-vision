import * as Dialog from '@radix-ui/react-dialog';
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from 'react';
import { useLocation } from 'react-router-dom';
import type { KeyRow } from '../messages.editor';
import { shortcuts as M } from '../messages.workscreen';
import { inPanel } from '../assistant/activity';
import { CloseIcon } from './icons';
import '../styles/workscreen.css';

/**
 * 단축키 목록 (?). 작업 화면(사진 화면, 크게 보기, 박스·마스크 편집기, 한 장씩 확인)이 자기 키를 등록하고,
 * 머리글의 `단축키` 단추나 ? 키가 맨 위(가장 나중에 열린) 화면의 키를 보인다. 크게 보기처럼 다른 화면 위에 열린
 * 창이 있으면 그 창의 키가 보이고, 닫으면 아래 화면의 키로 돌아간다. 사진 보기 키와 공통 키는 늘 같은 표로 붙는다.
 */

export type ViewerMode = 'view' | 'editor' | null;

interface Entry {
  id: number;
  screen: string;
  rows: readonly KeyRow[];
  viewer: ViewerMode;
}

let entries: Entry[] = [];
let nextId = 1;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((fn) => fn());
const subscribe = (fn: () => void) => {
  listeners.add(fn);
  return () => listeners.delete(fn);
};
const top = () => entries[entries.length - 1] ?? null;
const sameRows = (a: readonly KeyRow[], b: readonly KeyRow[]) =>
  a === b || (a.length === b.length && a.every((r, i) => r[0] === b[i]?.[0] && r[1] === b[i]?.[1]));

/** 화면 안의 `단축키 보기` 단추가 머리글의 목록을 연다 */
let opens = 0;
export function openShortcutSheet() {
  opens += 1;
  emit();
}

/** 이 화면의 키를 단축키 목록에 올린다 (화면이 사라지면 내려간다). */
export function useShortcuts(screen: string, rows: readonly KeyRow[], viewer: ViewerMode = null) {
  const id = useRef(0);
  useEffect(() => {
    id.current = nextId++;
    entries = [...entries, { id: id.current, screen, rows, viewer }];
    emit();
    return () => {
      entries = entries.filter((e) => e.id !== id.current);
      emit();
    };
    // 등록은 화면이 열릴 때 한 번. 키가 바뀌면 아래 효과가 고친다.
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const at = entries.findIndex((e) => e.id === id.current);
    const cur = entries[at];
    if (!cur || (cur.screen === screen && sameRows(cur.rows, rows) && cur.viewer === viewer))
      return;
    entries = entries.map((e) => (e.id === id.current ? { ...e, screen, rows, viewer } : e));
    emit();
  }, [screen, rows, viewer]);
}

/** 사진 화면(분류·이상 영역의 사진 판)은 따로 등록하지 않아도 이 경로에서 기본으로 보인다 */
const BOARD_PATH = /^\/p\/[^/]+\/data\/?$/;

const typing = (t: EventTarget | null) =>
  t instanceof HTMLElement &&
  (t.isContentEditable ||
    /^(TEXTAREA|SELECT)$/.test(t.tagName) ||
    (t instanceof HTMLInputElement &&
      !['checkbox', 'radio', 'range', 'button', 'submit'].includes(t.type)));

export function isSheetKey(e: Pick<KeyboardEvent, 'key' | 'ctrlKey' | 'metaKey' | 'altKey'>) {
  return e.key === '?' && !e.ctrlKey && !e.metaKey && !e.altKey;
}

/** 표에 보일 묶음: 이 화면, 사진 보기, 공통 */
export function sheetSections(entry: Pick<Entry, 'screen' | 'rows' | 'viewer'>) {
  const sections: { title: string; rows: readonly KeyRow[] }[] = [];
  const name = M.screenName[entry.screen] ?? entry.screen;
  const viewer = entry.viewer
    ? [...M.viewer, entry.viewer === 'editor' ? M.viewerPanEditor : M.viewerPanView]
    : [];
  // 한 키는 한 번만 적는다: 사진 보기와 공통 묶음에 이미 있는 키([ ], Esc …)는 화면 묶음에서 뺀다.
  const spelled = (key: string) => key.replace(/\s+/g, '');
  // 크게 보기에서는 사진이 여러 장일 때만 화살표와 [ ]를 함께 안내한다.
  const common = entry.screen === 'lightbox' ? M.commonWithoutPhotos : M.common;
  const shared = new Set([...viewer, ...common].map(([key]) => spelled(key)));
  const own = entry.rows.filter(([key]) => !shared.has(spelled(key)));
  if (own.length) sections.push({ title: `${M.section.screen} · ${name}`, rows: own });
  if (viewer.length) sections.push({ title: M.section.viewer, rows: viewer });
  sections.push({ title: M.section.common, rows: common });
  return sections;
}

const BOARD_ENTRY: Entry = { id: 0, screen: 'board', rows: M.board, viewer: null };

/** 머리글의 `단축키` 단추와 ? 키. 작업 화면에서만 보인다. */
export function ShortcutButton() {
  const current = useSyncExternalStore(subscribe, top);
  const { pathname } = useLocation();
  const entry = current ?? (BOARD_PATH.test(pathname) ? BOARD_ENTRY : null);
  const active = entry !== null;
  const [open, setOpen] = useState(false);
  // 열기 요청과 실제 초점 이동 사이에도 키 입력이 아래 사진으로 전달되면 안 된다.
  const requested = useRef(false);
  const opener = useRef<HTMLElement | null>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const changeOpen = useCallback((next: boolean) => {
    if (next && !requested.current) {
      const el = document.activeElement;
      if (el instanceof HTMLElement && !sheet.current?.contains(el)) opener.current = el;
    }
    requested.current = next;
    setOpen(next);
  }, []);
  const shown = useRef(entry);
  if (!open) shown.current = entry;
  const asked = useSyncExternalStore(subscribe, () => opens);
  const seen = useRef(asked);
  useEffect(() => {
    if (asked === seen.current) return;
    seen.current = asked;
    if (active) changeOpen(true);
  }, [asked, active, changeOpen]);

  useLayoutEffect(() => {
    if (!active) {
      changeOpen(false);
      return;
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.isComposing) return;
      if (requested.current) {
        if (e.key === 'Escape' || isSheetKey(e)) {
          // 아래 창의 Esc 처리보다 먼저 목록만 닫는다.
          e.preventDefault();
          e.stopImmediatePropagation();
          if (!e.repeat) changeOpen(false);
        } else if (!(e.target instanceof Node && sheet.current?.contains(e.target))) {
          // 목록이 열리거나 초점을 받기 전에 들어온 이동·판정 키도 막는다.
          e.preventDefault();
          e.stopImmediatePropagation();
        }
      } else if (isSheetKey(e) && !typing(e.target) && !inPanel(e)) {
        e.preventDefault();
        e.stopImmediatePropagation();
        if (!e.repeat) changeOpen(true);
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [active, changeOpen]);

  if (!entry && !open) return null;
  const sections = shown.current ? sheetSections(shown.current) : [];
  return (
    <Dialog.Root open={open} onOpenChange={changeOpen}>
      <Dialog.Trigger asChild>
        <button
          type="button"
          className="btn shortcut-btn"
          title={M.buttonTitle}
          aria-label={M.button}
          aria-keyshortcuts="?"
          hidden={!entry}
        >
          <svg
            width="20"
            height="20"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.7"
            strokeLinecap="round"
            aria-hidden="true"
          >
            <rect x="1.5" y="5" width="21" height="14" rx="2" />
            <path d="M5 9h.2M8.5 9h.2M12 9h.2M15.5 9h.2M19 9h.2M5 12h.2M8.5 12h.2M12 12h.2M15.5 12h.2M19 12h.2M8 15h8" />
          </svg>
          <span className="shortcut-btn-text">{M.button}</span>
        </button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay shortcut-overlay" />
        <Dialog.Content
          className="dialog-base shortcut-sheet"
          aria-describedby={undefined}
          ref={sheet}
          onCloseAutoFocus={(e) => {
            if (requested.current) {
              e.preventDefault();
              return;
            }
            const back = opener.current;
            opener.current = null;
            if (!back?.isConnected || back === document.body) return;
            e.preventDefault();
            back.focus({ preventScroll: true });
          }}
          onKeyDown={(e) => {
            if (e.key !== 'Tab') e.stopPropagation();
          }}
        >
          <div className="shortcut-head">
            <Dialog.Title className="shortcut-title">{M.title}</Dialog.Title>
            <Dialog.Close asChild>
              <button type="button" className="iconbtn" aria-label={M.close}>
                <CloseIcon />
              </button>
            </Dialog.Close>
          </div>
          <p className="small muted">{M.intro}</p>
          <div className="shortcut-sections">
            {sections.map((s) => (
              <section key={s.title} aria-label={s.title}>
                <h3>{s.title}</h3>
                <table className="keytable">
                  <tbody>
                    {s.rows.map(([key, action]) => (
                      <tr key={key + action}>
                        <th scope="row">
                          <kbd>{key}</kbd>
                        </th>
                        <td>{action}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            ))}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/** 테스트용: 등록을 비운다 */
export function resetShortcuts() {
  entries = [];
  emit();
}
