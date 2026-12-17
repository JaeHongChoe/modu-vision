import type { ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { Button } from '../../components/Button';
import { openShortcutSheet } from '../../components/ShortcutSheet';
import { shortcuts as SC } from '../../messages.workscreen';
import { classColor } from '../../domain/mask';
import { editorFrame as M } from '../../messages.editorFrame';

/** 제목 줄도 편집기가 실제로 연 사진과 함께 바꾼다. 저장을 기다리는 동안에는 먼저 넘어가지 않는다. */
export function EditorFile({ target, file }: { target: HTMLDivElement | null; file: string }) {
  return target
    ? createPortal(
        <bdi className="editor-file" title={file}>
          {file}
        </bdi>,
        target,
      )
    : null;
}

/**
 * 편집기 틀의 작은 부품: 되돌리기·다시 실행 단추, 접힌 옆 칸(rail), 칸 접기 단추.
 * 모든 라벨 편집기(박스, 회전 박스, 마스크, 보조 도구, 읽을 영역)가 같은 모양과 같은 키를 쓴다.
 */

function Svg({ children }: { children: ReactNode }) {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  );
}

export const UndoIcon = () => (
  <Svg>
    <path d="M9 14L4 9l5-5" />
    <path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11" />
  </Svg>
);
export const RedoIcon = () => (
  <Svg>
    <path d="M15 14l5-5-5-5" />
    <path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13" />
  </Svg>
);
/** 칸 접기·펴기 화살표. dir: 화살표가 가리키는 쪽 */
const Chevron = ({ dir }: { dir: 'left' | 'right' }) => (
  <Svg>{dir === 'left' ? <path d="M15 6l-6 6 6 6" /> : <path d="M9 6l6 6-6 6" />}</Svg>
);

/**
 * 되돌리기·다시 실행. 사진 위 첫 줄에 늘 보인다(편집 칸을 접어도). 남은 단계 수는 단추의 설명에 있다.
 */
export function UndoRedo({
  undo,
  redo,
  canUndo,
  canRedo,
  undoSteps,
  redoSteps,
  disabled = false,
}: {
  undo: () => void;
  redo: () => void;
  canUndo: boolean;
  canRedo: boolean;
  undoSteps?: number;
  redoSteps?: number;
  disabled?: boolean;
}) {
  return (
    <div className="undo-redo" role="group" aria-label={M.historyGroup}>
      <Button
        size="sm"
        className="icon-btn"
        aria-label={M.undo}
        aria-keyshortcuts="Control+Z"
        title={M.undoTitle(canUndo ? (undoSteps ?? 1) : 0)}
        disabled={disabled || !canUndo}
        onClick={undo}
      >
        <UndoIcon />
        <span className="undo-text">{M.undo}</span>
      </Button>
      <Button
        size="sm"
        className="icon-btn"
        aria-label={M.redo}
        aria-keyshortcuts="Control+Shift+Z"
        title={M.redoTitle(canRedo ? (redoSteps ?? 1) : 0)}
        disabled={disabled || !canRedo}
        onClick={redo}
      >
        <RedoIcon />
        <span className="undo-text">{M.redo}</span>
      </Button>
    </div>
  );
}

/** 펼친 칸의 머리에 놓는 접기 단추 */
export function CollapseButton({
  which,
  onClick,
}: {
  which: 'strip' | 'side';
  onClick: () => void;
}) {
  const label = which === 'strip' ? M.stripCollapse : M.sideCollapse;
  return (
    <Button
      size="sm"
      variant="ghost"
      className="icon-btn panel-collapse"
      aria-label={label}
      aria-expanded={true}
      title={label}
      onClick={onClick}
    >
      <Chevron dir={which === 'strip' ? 'left' : 'right'} />
    </Button>
  );
}

/** 접힌 사진 띠: 펼치기 단추와 지금 사진의 순번 */
export function StripRail({ position, onExpand }: { position: string; onExpand: () => void }) {
  return (
    <div className="det-rail det-rail-strip">
      <Button
        size="sm"
        variant="ghost"
        className="icon-btn"
        aria-label={M.stripExpand}
        aria-expanded={false}
        title={M.stripExpand}
        onClick={onExpand}
      >
        <Chevron dir="right" />
      </Button>
      <span className="rail-pos" aria-hidden="true">
        {position}
      </span>
    </div>
  );
}

/** 접힌 편집 칸: 펼치기 단추와 불량 종류(숫자 키와 같은 순서) */
export function SideRail({
  classes,
  active,
  disabled,
  onPick,
  onExpand,
}: {
  classes: readonly string[];
  active: string;
  disabled?: boolean;
  onPick: (cls: string) => void;
  onExpand: () => void;
}) {
  return (
    <div className="det-rail det-rail-side">
      <Button
        size="sm"
        variant="ghost"
        className="icon-btn"
        aria-label={M.sideExpand}
        aria-expanded={false}
        title={M.sideExpand}
        onClick={onExpand}
      >
        <Chevron dir="left" />
      </Button>
      {classes.length > 0 && (
        <div className="rail-classes" role="group" aria-label={M.railClasses}>
          {classes.slice(0, 9).map((c, i) => (
            <button
              key={c}
              type="button"
              className="rail-class"
              aria-pressed={active === c}
              aria-label={M.railClass(i + 1, c)}
              title={M.railClass(i + 1, c)}
              disabled={disabled}
              onClick={() => onPick(c)}
            >
              <i style={{ background: classColor(classes, c) }} aria-hidden="true" />
              <span aria-hidden="true">{i + 1}</span>
            </button>
          ))}
        </div>
      )}
      {/* 편집 칸의 `키보드 사용법 보기`가 접혀 있어도 키 목록을 열 수 있다 (? 키와 같다) */}
      <Button
        size="sm"
        variant="ghost"
        className="icon-btn rail-keys"
        aria-label={SC.open}
        aria-keyshortcuts="?"
        title={`${SC.open} (?)`}
        onClick={openShortcutSheet}
      >
        <kbd aria-hidden="true">?</kbd>
      </Button>
    </div>
  );
}
