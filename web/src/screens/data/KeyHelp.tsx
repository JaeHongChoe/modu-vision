import { keys as K, type KeyRow } from '../../messages.editor';
import { labelEditKeys as LK } from '../../messages.labeledit';
import { shortcuts as SC } from '../../messages.workscreen';
import { Button } from '../../components/Button';
import { openShortcutSheet, useShortcuts, type ViewerMode } from '../../components/ShortcutSheet';

/**
 * 편집기의 키 안내. 키 표는 모든 작업 화면이 함께 쓰는 단축키 목록(? 키, 머리글의 `단축키`)에 올리고,
 * 여기에는 그 목록을 여는 한 줄만 둔다. 모든 사진 편집 화면이 같은 표 모양과 같은 키를 쓴다.
 */
export function KeyHelp({
  rows,
  screen = 'editor',
  viewer = null,
  hidden = false,
}: {
  rows: readonly KeyRow[];
  /** 단축키 목록의 화면 이름 (messages.workscreen의 screenName) */
  screen?: string;
  /** 공통 사진 보기를 쓰는 화면이면 그 끌기 방식 */
  viewer?: ViewerMode;
  /** 키 표만 단축키 목록에 올리고 줄은 그리지 않는다 (편집 칸을 접었을 때) */
  hidden?: boolean;
}) {
  useShortcuts(screen, rows, viewer);
  if (hidden) return null;
  return (
    <p className="small keyhelp-line">
      <Button size="sm" variant="ghost" onClick={openShortcutSheet} aria-keyshortcuts="?">
        {SC.open} <kbd aria-hidden="true">?</kbd>
      </Button>
    </p>
  );
}

/** 박스 편집기의 키표 (사전 박스가 있는 사진이면 제안 키를 더한다) */
export function boxKeyRows(opts: {
  rotated: boolean;
  direction: boolean;
  proposals: boolean;
  viewOnly?: boolean;
}) {
  if (opts.viewOnly) return [K.photos, K.overlay];
  return [
    K.photos,
    // 확인하는 두 키는 접히지 않는 윗줄에 둔다.
    opts.proposals ? LK.confirmProposals : LK.confirm,
    K.noDefect,
    LK.classes,
    K.undo,
    LK.over,
    K.move,
    K.resize,
    K.remove,
    K.escape,
    LK.added,
    K.overlay,
    ...(opts.rotated ? [K.rotate] : []),
    ...(opts.rotated && opts.direction ? [K.head] : []),
    ...(opts.proposals ? [K.proposalAccept, K.proposalNext] : []),
  ];
}

export const maskKeyRows: readonly KeyRow[] = [
  K.photos,
  LK.confirmMask,
  K.noDefectMask,
  K.classesMask,
  K.undo,
  K.maskTools,
  K.maskBrush,
  K.maskCursor,
  K.escape,
  K.overlayMask,
  LK.save,
];

export const regionKeyRows: readonly KeyRow[] = [K.undo, K.move, K.resize, K.remove, K.escape];
