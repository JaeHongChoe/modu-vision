import * as AlertDialog from '@radix-ui/react-alert-dialog';
import { useId, useState } from 'react';
import type { WrongPhoto } from '../../api';
import { Button } from '../../components/Button';
import { useDialogReturnFocus } from '../../components/useDialogReturnFocus';
import { relabelGood as M } from '../../messages.review';

/**
 * 놓친 불량(정답은 불량, 모델은 양품)의 이름표를 양품으로 바꾸는 일은 그 불량을 학습·평가 자료에서 지운다.
 * 한 번 누름으로 하지 않고, 사유를 적어 확인한 뒤에만 바꾼다.
 */
export function isMissedDefectToGood(w: WrongPhoto, normalLabel: string | null): boolean {
  return (
    normalLabel !== null &&
    w.ai.label === normalLabel &&
    w.truth.label !== normalLabel &&
    w.actions.some((a) => a.action === 'relabel')
  );
}

export function RelabelGoodDialog({
  photo,
  normalLabel,
  busy,
  onCancel,
  onConfirm,
}: {
  photo: WrongPhoto | { count: number } | null;
  normalLabel: string;
  busy: boolean;
  onCancel: () => void;
  onConfirm: (reason: string) => void;
}) {
  const open = photo !== null;
  const returnFocus = useDialogReturnFocus(open);
  const [reason, setReason] = useState('');
  const field = useId();
  const clean = reason.trim();
  return (
    <AlertDialog.Root
      open={open}
      onOpenChange={(next) => {
        if (!next) {
          setReason('');
          onCancel();
        }
      }}
    >
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="overlay" />
        <AlertDialog.Content className="dialog-base modal" onCloseAutoFocus={returnFocus}>
          <form
            className="modal-in"
            onSubmit={(e) => {
              e.preventDefault();
              if (clean.length < M.minReason || busy) return;
              onConfirm(clean);
              setReason('');
            }}
          >
            <AlertDialog.Title asChild>
              <h2>{M.title(normalLabel)}</h2>
            </AlertDialog.Title>
            <AlertDialog.Description asChild>
              <div className="stack">
                {photo && 'photo' in photo && <p className="small mono">{photo.photo.file}</p>}
                <p>
                  {photo && 'count' in photo
                    ? M.bulk(photo.count)
                    : M.body(photo?.truth.label ?? '', normalLabel)}
                </p>
                <p className="small">{M.when}</p>
              </div>
            </AlertDialog.Description>
            <label className="field" htmlFor={field}>
              <span className="flabel">{M.reason}</span>
              <textarea
                id={field}
                className="input"
                maxLength={500}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                aria-describedby={field + '-hint'}
              />
              <span className="hint" id={field + '-hint'}>
                {M.reasonHint}
              </span>
            </label>
            <div className="modal-acts">
              <AlertDialog.Cancel asChild>
                <Button type="button">{M.keep}</Button>
              </AlertDialog.Cancel>
              <Button type="submit" variant="danger" disabled={busy || clean.length < M.minReason}>
                {M.confirm(normalLabel)}
              </Button>
            </div>
          </form>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
