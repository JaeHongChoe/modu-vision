import { useState } from 'react';
import { Button } from '../../components/Button';
import { userForm as F } from '../../messages.signin';

export interface HandoverPassword {
  username: string;
  password: string;
}

/**
 * 추가하거나 비밀번호를 재설정한 사람에게 전달할 임시 비밀번호.
 * 이 화면의 메모리에만 있고, 지우거나 다음 사람의 것으로 바뀌거나 화면을 떠나면 사라진다.
 */
export function Handover({
  username,
  password,
  onClear,
}: HandoverPassword & { onClear: () => void }) {
  const [copied, setCopied] = useState<boolean | null>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(password);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };
  return (
    <div className="team-handover" role="group" aria-label={F.handover(username)}>
      <p>
        <b>{F.handover(username)}</b> <span className="mono">{password}</span>
      </p>
      <p className="small muted">{F.handoverNote}</p>
      <div className="row">
        <Button size="sm" onClick={() => void copy()}>
          {F.copy}
        </Button>
        <Button size="sm" onClick={onClear}>
          {F.clear}
        </Button>
        {copied !== null && (
          <span className="small" role="status">
            {copied ? F.copied : F.copyFailed}
          </span>
        )}
      </div>
    </div>
  );
}
