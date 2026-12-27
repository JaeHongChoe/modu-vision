import { useId, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import type { WithdrawnCopiesRemain } from '../../api';
import { Button } from '../../components/Button';
import { formatDateTime, formatShortId } from '../../domain/format';
import { admin as A } from '../../messages.admin';
import { field } from '../../messages.field';
import { operatePath } from '../operation/paths';

const M = A.folders.withdrawn;

/**
 * 합격을 거둔 사진의 사본이 합격 폴더에 남아 있을 수 있어 등록을 해제하지 않았다.
 * 어느 검사의 어느 파일인지 보이고, 비밀번호와 처리 내용을 받아야만 그대로 해제한다.
 */
export function WithdrawnCopies({
  name,
  held,
  problem,
  busy,
  locked,
  onRelease,
  onClose,
}: {
  name: string | null;
  held: WithdrawnCopiesRemain;
  /** 비밀번호가 틀렸거나 처리 내용이 모자라는 등 마지막 해제 요청의 거절 */
  problem: ReactNode;
  busy: boolean;
  locked: boolean;
  onRelease: (body: { password: string; statement: string; copies: string }) => void;
  onClose: () => void;
}) {
  const id = useId();
  const [statement, setStatement] = useState('');
  const [password, setPassword] = useState('');
  const { items } = held;
  return (
    <div className="stack">
      <strong>{items.length ? M.title(name, items.length) : M.cleared}</strong>
      {held.code === 'withdrawn_copies_changed' && items.length > 0 && <span>{M.changed}</span>}
      {items.length > 0 && (
        <>
          <span>{M.why}</span>
          <div
            className="table-scroll withdrawn-copies"
            role="region"
            aria-label={M.list}
            tabIndex={0}
          >
            <table className="data-table" aria-label={M.list}>
              <thead>
                <tr>
                  <th scope="col">{M.project}</th>
                  <th scope="col">{M.inspection}</th>
                  <th scope="col">{M.file}</th>
                  <th scope="col">{M.at}</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={`${item.projectId}-${item.run}-${item.photoId}`}>
                    <td>{item.project}</td>
                    <td>
                      <Link
                        className="link"
                        to={operatePath(item.projectId, `inspect/${encodeURIComponent(item.run)}`)}
                      >
                        {field.send.selection(formatShortId(item.run), String(item.photoId))}
                      </Link>
                    </td>
                    <td className="mono small folder-path">{item.file}</td>
                    <td className="small">{formatDateTime(item.at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <form
            className="stack"
            onSubmit={(event) => {
              event.preventDefault();
              if (busy || locked || !statement.trim() || !password) return;
              onRelease({ password, statement: statement.trim(), copies: held.copies });
              setPassword('');
            }}
          >
            <span>{M.override}</span>
            <div className="field">
              <label htmlFor={id + '-statement'}>{M.statement}</label>
              <textarea
                id={id + '-statement'}
                className="input"
                rows={2}
                maxLength={1000}
                required
                aria-describedby={id + '-hint'}
                value={statement}
                onChange={(event) => setStatement(event.target.value)}
              />
              <span className="hint" id={id + '-hint'}>
                {M.statementHint}
              </span>
            </div>
            <div className="field">
              <label htmlFor={id + '-password'}>{M.password}</label>
              <input
                id={id + '-password'}
                className="input"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
            </div>
            {problem && <div className="form-error">{problem}</div>}
            <div className="row">
              <Button
                type="submit"
                variant="danger"
                disabled={busy || locked || !statement.trim() || !password}
              >
                {busy ? M.submitting : M.submit}
              </Button>
              <Button disabled={busy} onClick={onClose}>
                {M.close}
              </Button>
            </div>
          </form>
        </>
      )}
      {!items.length && (
        <div>
          <Button size="sm" onClick={onClose}>
            {M.close}
          </Button>
        </div>
      )}
    </div>
  );
}
