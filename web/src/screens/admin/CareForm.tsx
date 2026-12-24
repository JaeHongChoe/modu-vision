import { useId, useRef, useState, type ReactNode } from 'react';
import { ApiError } from '../../api';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { care as C } from '../../messages.serverCare';

/**
 * 본인 비밀번호를 다시 받는 관리 작업 한 건. 비밀번호는 입력 칸에만 있고, 요청을 보내면 결과와 관계없이 비운다.
 * `onSubmit`은 요청을 보낸다. 잘못 입력했으면 다시 입력하도록 입력 칸에 초점을 둔다.
 */
export function CareForm({
  label,
  submit,
  busy,
  disabled = false,
  danger = false,
  account = true,
  error,
  children,
  extra,
  onSubmit,
}: {
  /** 화면에 같은 이름의 입력 칸이 여럿이므로 어느 작업의 비밀번호인지 함께 읽힌다. */
  label: string;
  submit: string;
  busy: boolean;
  disabled?: boolean;
  danger?: boolean;
  /** 계정이 없는 설치에서는 비밀번호를 묻지 않는다. */
  account?: boolean;
  error: unknown;
  children?: ReactNode;
  /** 비밀번호를 함께 쓰는 둘째 단추 */
  extra?: { label: string; disabled?: boolean; onSubmit: (password: string) => void };
  onSubmit: (password: string) => void;
}) {
  const id = useId();
  const password = useRef<HTMLInputElement>(null);
  const send = (action: (password: string) => void) => {
    if (busy) return;
    if (!account) return action('');
    const secret = password.current?.value;
    if (!secret) {
      password.current?.focus();
      password.current?.reportValidity();
      return;
    }
    password.current!.value = '';
    action(secret);
  };
  return (
    <form
      className="stack care-form"
      aria-label={label}
      onSubmit={(event) => {
        event.preventDefault();
        if (!disabled) send(onSubmit);
      }}
    >
      {children}
      {account && (
        <div className="field">
          <label htmlFor={id}>{C.password}</label>
          <input
            id={id}
            ref={password}
            className="input"
            type="password"
            aria-label={`${C.password} · ${label}`}
            required
            autoComplete="current-password"
            disabled={busy}
            aria-describedby={`${id}-hint`}
          />
          <span className="hint" id={`${id}-hint`}>
            {C.passwordHint}
          </span>
        </div>
      )}
      {error ? <FormError>{error instanceof ApiError ? error.message : C.failed}</FormError> : null}
      <div className="row">
        <Button
          type="submit"
          size="sm"
          variant={danger ? 'danger' : 'primary'}
          disabled={disabled || busy}
        >
          {busy ? C.working : submit}
        </Button>
        {extra && (
          <Button size="sm" disabled={busy || extra.disabled} onClick={() => send(extra.onSubmit)}>
            {extra.label}
          </Button>
        )}
      </div>
    </form>
  );
}

/** 서버에서 그대로 실행할 명령. 줄바꿈과 공백을 바꾸지 않는다. */
export function Command({ text, label }: { text: string; label: string }) {
  const [state, setState] = useState<'copied' | 'failed' | null>(null);
  return (
    <div className="care-command">
      <pre className="mono small" tabIndex={0} aria-label={label}>
        {text.trimEnd()}
      </pre>
      <div className="row">
        <Button
          size="sm"
          aria-label={`${C.copy} · ${label}`}
          onClick={() => {
            // 보안 연결이 아니면 clipboard 자체가 없다.
            Promise.resolve()
              .then(() => navigator.clipboard.writeText(text.trimEnd() + '\n'))
              .then(
                () => setState('copied'),
                () => setState('failed'),
              );
          }}
        >
          {C.copy}
        </Button>
        <span className="small muted" role="status">
          {state === 'copied' ? C.copied : state === 'failed' ? C.copyFailed : ''}
        </span>
      </div>
    </div>
  );
}

/** 빈 칸은 숫자가 아니다. `Number('')`은 0이라 자동 삭제 끔으로 읽힐 수 있다. */
export function wholeNumber(text: string, low: number, high: number): number | null {
  if (!/^\d{1,6}$/.test(text.trim())) return null;
  const n = Number(text.trim());
  return n >= low && n <= high ? n : null;
}
