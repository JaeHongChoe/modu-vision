import {
  useId,
  useRef,
  useState,
  type ClipboardEvent,
  type DragEvent,
  type FormEvent,
} from 'react';
import { validUsername, type User } from '../../api/session';
import { Button, LinkButton } from '../../components/Button';
import { accounts as M } from '../../messages';
import { newUser as N } from '../../messages.team';

type NameField = 'username' | 'optionalDisplay' | 'display';
const controls = /[\p{Cc}\p{Cs}\u2028\u2029]/u;

function issue(field: NameField, value: string) {
  const username = field === 'username';
  const name = username ? value : value.trim();
  const count = Array.from(name).length;
  if (count > 80) return N.nameTooLong(username, count);
  if (username) return count >= 3 && !validUsername(value) ? M.usernameInvalid : '';
  return controls.test(value) || (!name && field === 'display') ? M.displayNameInvalid : '';
}

// maxlength는 붙여 넣은 아이디의 끝을 잘라 내며, 서버와 달리 한 문자를 두 자리로 세기도 한다.
// 한 줄 입력란이 줄바꿈을 공백으로 바꾸기 전에 명단을 여러 줄 복사한 경우도 막는다.
export function useAccountName(field: NameField, help?: string) {
  const [error, setError] = useState('');
  const [canKeep, setCanKeep] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  function checkTransfer(
    event: ClipboardEvent<HTMLInputElement> | DragEvent<HTMLInputElement>,
    data: DataTransfer,
  ) {
    if (!controls.test(data.getData('text/plain'))) return;
    event.preventDefault();
    const current = event.currentTarget;
    setCanKeep(current.validity.valid && !issue(field, current.value));
    setError(N.singleLine(field === 'username' ? M.username : M.displayName));
  }
  return {
    error,
    props: {
      ref: input,
      'aria-invalid': error ? true : undefined,
      'aria-describedby': error ? id : help,
      onInput: (event: FormEvent<HTMLInputElement>) => {
        setCanKeep(false);
        setError(issue(field, event.currentTarget.value));
      },
      onPaste: (event: ClipboardEvent<HTMLInputElement>) =>
        checkTransfer(event, event.clipboardData),
      onDrop: (event: DragEvent<HTMLInputElement>) => checkTransfer(event, event.dataTransfer),
    },
    notice: error && (
      <span id={id} role="alert" className="form-error">
        {error}{' '}
        {canKeep && (
          <LinkButton
            onClick={() => {
              setCanKeep(false);
              setError('');
              input.current?.focus();
            }}
          >
            {N.keepValue}
          </LinkButton>
        )}
      </span>
    ),
  };
}

export function DisplayNameForm({
  user,
  onSave,
}: {
  user: User;
  onSave: (
    seen: User,
    value: string,
    onChanged: (current: User) => void,
  ) => Promise<boolean | void>;
}) {
  const display = useAccountName('display');
  const [draft, setDraft] = useState<{ text: string; seen: User } | null>(null);
  const text = draft?.text ?? user.display_name ?? user.username;
  return (
    <form
      className="row team-rename"
      onSubmit={(event) => {
        event.preventDefault();
        if (display.error) return;
        void onSave(draft?.seen ?? user, text, (current) => {
          setDraft((d) => d && { ...d, seen: current });
        }).then((saved) => {
          if (saved) setDraft(null);
        });
      }}
    >
      <input
        className="input sm"
        name="display_name"
        required
        value={text}
        onChange={(event) => setDraft({ text: event.target.value, seen: draft?.seen ?? user })}
        aria-label={M.displayName + ' (' + user.username + ')'}
        {...display.props}
      />
      <Button size="sm" type="submit" disabled={!!display.error}>
        {M.saveDisplayName}
      </Button>
      {display.notice}
    </form>
  );
}
