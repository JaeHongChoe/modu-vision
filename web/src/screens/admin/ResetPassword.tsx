import * as AlertDialog from '@radix-ui/react-alert-dialog';
import { useId, useRef, useState } from 'react';
import type { User } from '../../api/session';
import { Button } from '../../components/Button';
import { accounts as M, common } from '../../messages';
import { userForm as F } from '../../messages.signin';
import { userList as U } from '../../messages.team';
import { temporaryPassword } from './temporaryPassword';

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
  onSave: (password: string) => Promise<boolean | void>;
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
  const generate = () => {
    const field = input.current;
    if (!field) return;
    field.value = temporaryPassword(user.username);
    // 앞선 제출에서 남은 형식 안내를 지운다.
    field.dispatchEvent(new Event('input', { bubbles: true }));
    field.focus();
    field.select();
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
    void onSave(field.value).then((sent) => {
      if (sent === false) setConfirm(false);
      else clear();
    });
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
        {/* 다른 사람에게 전달할 비밀번호는 새 사용자 양식처럼 보이는 글자 칸이다. 암호 칸이면 브라우저가 관리자의
            비밀번호로 저장하겠느냐고 묻는다. 본인의 비밀번호는 전달하지 않으므로 가린다. */}
        <input
          ref={input}
          className="input sm"
          name="password"
          type={own ? 'password' : 'text'}
          required
          minLength={12}
          autoComplete={own ? 'new-password' : 'off'}
          autoCapitalize="none"
          spellCheck={false}
          aria-label={M.resetAria(user.username)}
          placeholder={M.newPassword}
        />
        <Button size="sm" type="submit">
          {M.reset}
        </Button>
      </form>
      {!own && (
        <Button size="sm" aria-label={F.generateFor(user.username)} onClick={generate}>
          {F.generate}
        </Button>
      )}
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
