import * as AlertDialog from '@radix-ui/react-alert-dialog';
import * as Dialog from '@radix-ui/react-dialog';
import { useId, useState, type ReactNode } from 'react';
import { useDialogReturnFocus } from './useDialogReturnFocus';
import { Button } from './Button';
import { CloseIcon } from './icons';

interface ConfirmDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  body: ReactNode;
  details?: ReactNode;
  keepLabel: string;
  confirmLabel: string;
  /** 지우거나 되돌리기 어려운 일이 아니면 'primary' */
  tone?: 'danger' | 'primary';
  onConfirm: () => void;
  'data-help'?: string;
}

/** 되돌리기 어려운 일 앞의 확인 대화상자. 처음 포커스는 안전한 쪽(계속)에 둔다. */
export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  body,
  details,
  keepLabel,
  confirmLabel,
  tone = 'danger',
  onConfirm,
  'data-help': helpHref,
}: ConfirmDialogProps) {
  const returnFocus = useDialogReturnFocus(open);
  return (
    <AlertDialog.Root open={open} onOpenChange={onOpenChange}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="overlay" />
        <AlertDialog.Content
          className="dialog-base modal"
          data-help={helpHref}
          onCloseAutoFocus={returnFocus}
        >
          <div className="modal-in">
            <AlertDialog.Title asChild>
              <h2>{title}</h2>
            </AlertDialog.Title>
            <AlertDialog.Description>{body}</AlertDialog.Description>
            {details}
            <div className="modal-acts">
              <AlertDialog.Cancel asChild>
                <Button>{keepLabel}</Button>
              </AlertDialog.Cancel>
              <AlertDialog.Action asChild>
                <Button variant={tone} onClick={onConfirm}>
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
  'data-help'?: string;
  requireMatch?: boolean;
  onConfirm: () => void;
}

/**
 * 감사 기록이 남는 위험한 결정 앞의 확인: 내용을 보이고, 정해진 문구를 그대로 입력해야 확인할 수 있다.
 * 처음 포커스는 입력 칸에 두고, 닫기(Esc·취소)는 언제나 된다. 확인해도 바로 닫지 않고 부르는 쪽이 닫는다.
 */
export function TypedConfirmDialog(props: TypedConfirmProps) {
  // 저장에 성공해 바깥에서 닫은 경우에도 이전 확인 문구를 다시 쓸 수 없어야 합니다.
  return props.open ? <OpenTypedConfirm key={props.word} {...props} /> : null;
}

function OpenTypedConfirm({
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
  'data-help': helpHref,
  requireMatch,
  onConfirm,
}: TypedConfirmProps) {
  const [typed, setTyped] = useState('');
  const [tried, setTried] = useState(false);
  const returnFocus = useDialogReturnFocus(open);
  const inputId = useId();
  const matches = typed.trim() === word;
  const readOnly = !!requireMatch && busy;
  const showMismatch = (tried || (!!requireMatch && typed.length > 0)) && !matches && !readOnly;
  return (
    <AlertDialog.Root open={open} onOpenChange={onOpenChange}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="overlay" />
        <AlertDialog.Content
          className="dialog-base modal"
          data-help={helpHref}
          onCloseAutoFocus={returnFocus}
        >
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
                readOnly={readOnly}
                aria-invalid={showMismatch}
                aria-describedby={showMismatch ? inputId + '-err' : undefined}
                onChange={(e) => setTyped(e.target.value)}
              />
              {showMismatch && (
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
              <Button type="submit" variant="danger" disabled={busy || (requireMatch && !matches)}>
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
  const returnFocus = useDialogReturnFocus(open);
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content
          className={`dialog-base drawer${wide ? ' wide' : ''}`}
          aria-describedby={undefined}
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            const root = event.currentTarget as HTMLElement;
            root.querySelector<HTMLButtonElement>('.drawer-head .iconbtn')?.focus();
          }}
          onCloseAutoFocus={returnFocus}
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
