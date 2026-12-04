import { keys as K, type KeyRow } from '../../messages.editor';

/** 편집기의 `키보드 사용법` 접힘. 모든 사진 편집 화면이 같은 표 모양과 같은 키를 쓴다. */
export function KeyHelp({ rows, open }: { rows: readonly KeyRow[]; open?: boolean }) {
  return (
    <details className="adv" open={open}>
      <summary>{K.summary}</summary>
      <div className="body">
        <table className="keytable" aria-label={K.summary}>
          <tbody>
            {rows.map(([key, action]) => (
              <tr key={key + action}>
                <th scope="row">
                  <kbd>{key}</kbd>
                </th>
                <td>{action}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

/** 박스 편집기의 키표 (사전 박스가 있는 사진이면 제안 키를 더한다) */
export function boxKeyRows(opts: { rotated: boolean; direction: boolean; proposals: boolean }) {
  return [
    K.photos,
    K.classes,
    K.undo,
    K.move,
    K.resize,
    K.remove,
    K.escape,
    K.noDefect,
    K.overlay,
    ...(opts.rotated ? [K.rotate] : []),
    ...(opts.rotated && opts.direction ? [K.head] : []),
    ...(opts.proposals ? [K.proposalAccept, K.proposalNext, K.proposalConfirm] : []),
  ];
}

export const maskKeyRows: readonly KeyRow[] = [
  K.photos,
  K.classesMask,
  K.undo,
  K.maskTools,
  K.maskBrush,
  K.maskZoom,
  K.maskCursor,
  K.escape,
  K.noDefectMask,
  K.overlayMask,
  K.maskSave,
];

export const regionKeyRows: readonly KeyRow[] = [K.undo, K.move, K.resize, K.remove, K.escape];
