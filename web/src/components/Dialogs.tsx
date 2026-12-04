import * as AlertDialog from '@radix-ui/react-alert-dialog';
import * as Dialog from '@radix-ui/react-dialog';
import { useId, useRef, useState, type ReactNode } from 'react';
import { Button } from './Button';
import { CloseIcon } from './icons';

interface ConfirmDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  body: string;
  keepLabel: string;
  confirmLabel: string;
  onConfirm: () => void;
}

/** 되돌리기 어려운 일 앞의 확인 대화상자. 처음 포커스는 안전한 쪽(계속)에 둔다. */
export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  body,
  keepLabel,
  confirmLabel,
  onConfirm,
}: ConfirmDialogProps) {
  return (
    <AlertDialog.Root open={open} onOpenChange={onOpenChange}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="overlay" />
        <AlertDialog.Content className="dialog-base modal">
          <div className="modal-in">
            <AlertDialog.Title asChild>
              <h2>{title}</h2>
            </AlertDialog.Title>
            <AlertDialog.Description>{body}</AlertDialog.Description>
            <div className="modal-acts">
              <AlertDialog.Cancel asChild>
                <Button>{keepLabel}</Button>
              </AlertDialog.Cancel>
              <AlertDialog.Action asChild>
                <Button variant="danger" onClick={onConfirm}>
                  {confirmLabel}
                </Button>
              </AlertDialog.Action>
            </div>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}

interface TypedConfirmProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  /** 확인 전에 읽을 내용 (지금의 근거 등) */
  children: ReactNode;
  /** 그대로 입력해야 확인 단추가 켜지는 문구 */
  word: string;
  typeLabel: string;
  mismatch: string;
  keepLabel: string;
  confirmLabel: string;
  busy?: boolean;
  /** 서버 거절 등 대화상자 안에 보일 오류 */
  error?: string | null;
  onConfirm: () => void;
}

/**
 * 감사 기록이 남는 위험한 결정 앞의 확인: 내용을 보이고, 정해진 문구를 그대로 입력해야 확인할 수 있다.
 * 처음 포커스는 입력 칸에 두고, 닫기(Esc·취소)는 언제나 된다. 확인해도 바로 닫지 않고 부르는 쪽이 닫는다.
 */
export function TypedConfirmDialog({
  open,
  onOpenChange,
  title,
  children,
  word,
  typeLabel,
  mismatch,
  keepLabel,
  confirmLabel,
  busy,
  error,
  onConfirm,
}: TypedConfirmProps) {
  const [typed, setTyped] = useState('');
  const [tried, setTried] = useState(false);
  const inputId = useId();
  const matches = typed.trim() === word;
  return (
    <AlertDialog.Root
      open={open}
      onOpenChange={(next) => {
        if (!next) {
          setTyped('');
          setTried(false);
        }
        onOpenChange(next);
      }}
    >
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="overlay" />
        <AlertDialog.Content className="dialog-base modal">
          <form
            className="modal-in"
            onSubmit={(e) => {
              e.preventDefault();
              setTried(true);
              if (matches && !busy) onConfirm();
            }}
          >
            <AlertDialog.Title asChild>
              <h2>{title}</h2>
            </AlertDialog.Title>
            <AlertDialog.Description asChild>
              <div className="stack">{children}</div>
            </AlertDialog.Description>
            <div className="field">
              <label className="flabel" htmlFor={inputId}>
                {typeLabel}
              </label>
              <input
                id={inputId}
                className="input"
                autoComplete="off"
                autoFocus
                value={typed}
                aria-invalid={tried && !matches}
                aria-describedby={tried && !matches ? inputId + '-err' : undefined}
                onChange={(e) => setTyped(e.target.value)}
              />
              {tried && !matches && (
                <p id={inputId + '-err'} className="form-error">
                  {mismatch}
                </p>
              )}
            </div>
            {error && (
              <p className="form-error" role="alert">
                {error}
              </p>
            )}
            <div className="modal-acts">
              <AlertDialog.Cancel asChild>
                <Button>{keepLabel}</Button>
              </AlertDialog.Cancel>
              <Button type="submit" variant="danger" disabled={busy}>
                {confirmLabel}
              </Button>
            </div>
          </form>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}

interface DrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  closeLabel: string;
  children: ReactNode;
  /** 표나 미리보기가 들어가는 서랍은 넓게 연다 */
  wide?: boolean;
}

/** 오른쪽에서 나오는 서랍 */
export function Drawer({ open, onOpenChange, title, closeLabel, children, wide }: DrawerProps) {
  // 여는 단추가 Dialog.Trigger가 아니어도(메뉴 항목 등) 닫으면 연 자리로 초점을 돌려 둔다.
  const opener = useRef<HTMLElement | null>(null);
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content
          className={`dialog-base drawer${wide ? ' wide' : ''}`}
          aria-describedby={undefined}
          onOpenAutoFocus={() => {
            opener.current = document.activeElement as HTMLElement | null;
          }}
          onCloseAutoFocus={(event) => {
            if (!opener.current?.isConnected) return;
            event.preventDefault();
            opener.current.focus();
          }}
        >
          <div className="drawer-in">
            <div className="drawer-head">
              <Dialog.Title asChild>
                <h2>{title}</h2>
              </Dialog.Title>
              <Dialog.Close asChild>
                <button type="button" className="iconbtn" aria-label={closeLabel}>
                  <CloseIcon />
                </button>
              </Dialog.Close>
            </div>
            {children}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
