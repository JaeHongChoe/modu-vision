import * as AlertDialog from '@radix-ui/react-alert-dialog';
import { useId, useRef, useState } from 'react';
import type { User } from '../../api/session';
import { Button } from '../../components/Button';
import { accounts as M, common } from '../../messages';
import { userList as U } from '../../messages.team';

// 다른 계정은 임시 비밀번호가 된다. 본인 계정은 즉시 모든 로그인이 끝나므로 다시 입력해 확인한다.
export function ResetPassword({
  user,
  own,
  blocked,
  onSave,
}: {
  user: User;
  own: boolean;
  blocked: boolean;
  onSave: (password: string) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [confirm, setConfirm] = useState(false);
  const [mismatch, setMismatch] = useState(false);
  const hint = useId();
  const clear = () => {
    setConfirm(false);
    setMismatch(false);
    if (input.current) input.current.value = '';
  };
  // 비밀번호를 상태에 두지 않고, 확인을 취소해도 두 입력을 모두 지운다.
  const submit = (check?: HTMLInputElement) => {
    const field = input.current;
    if (blocked || !field || !field.reportValidity()) return;
    if (own && (!check || check.value !== field.value)) {
      setMismatch(true);
      check?.focus();
      return;
    }
    onSave(field.value);
    clear();
  };
  return (
    <>
      <form
        className="row"
        onSubmit={(event) => {
          event.preventDefault();
          if (own) setConfirm(true);
          else submit();
        }}
      >
        <input
          ref={input}
          className="input sm"
          name="password"
          type="password"
          required
          minLength={12}
          autoComplete="new-password"
          aria-label={M.resetAria(user.username)}
          placeholder={M.newPassword}
        />
        <Button size="sm" type="submit">
          {M.reset}
        </Button>
      </form>
      {own && (
        <AlertDialog.Root
          open={confirm}
          onOpenChange={(open) => {
            if (!open) clear();
          }}
        >
          <AlertDialog.Portal>
            <AlertDialog.Overlay className="overlay" />
            <AlertDialog.Content
              className="dialog-base modal"
              onCloseAutoFocus={(event) => {
                if (input.current && !input.current.matches(':disabled')) {
                  event.preventDefault();
                  input.current.focus();
                }
              }}
            >
              <form
                className="modal-in"
                onSubmit={(event) => {
                  event.preventDefault();
                  const check = event.currentTarget.elements.namedItem('confirmation');
                  if (check instanceof HTMLInputElement) submit(check);
                }}
              >
                <AlertDialog.Title asChild>
                  <h2>{U.resetTitle}</h2>
                </AlertDialog.Title>
                <AlertDialog.Description>
                  {U.resetOwn(user.username, user.password_login !== false)}
                </AlertDialog.Description>
                <label className="field">
                  {M.confirmPassword}
                  <input
                    name="confirmation"
                    required
                    type="password"
                    className="input"
                    autoComplete="new-password"
                    aria-invalid={mismatch || undefined}
                    aria-describedby={mismatch ? hint : undefined}
                    onInput={() => setMismatch(false)}
                  />
                </label>
                {mismatch && (
                  <p className="form-error" role="alert" id={hint}>
                    {M.confirmMismatch}
                  </p>
                )}
                <div className="modal-acts">
                  <AlertDialog.Cancel asChild>
                    <Button>{common.cancel}</Button>
                  </AlertDialog.Cancel>
                  <Button variant="danger" type="submit" disabled={blocked}>
                    {M.reset}
                  </Button>
                </div>
              </form>
            </AlertDialog.Content>
          </AlertDialog.Portal>
        </AlertDialog.Root>
      )}
    </>
  );
}
