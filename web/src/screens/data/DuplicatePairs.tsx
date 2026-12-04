import type { DuplicatePair } from '../../domain/dataset';
import { Button } from '../../components/Button';
import { checks as M } from '../../messages';

const SHOWN = 8;

/**
 * 자동 점검의 중복 사진: 어떤 파일 둘이 같은 사진인지와 각각의 이름표를 보인다.
 * 이름표가 서로 다른 쌍은 먼저 두고, 어느 이름표가 맞는지 정하게 한다(다른 쪽의 같은 사진을 삭제).
 */
export function DuplicatePairs({
  pairs,
  total,
  disabled,
  onKeep,
}: {
  pairs: DuplicatePair[];
  total: number;
  disabled: boolean;
  /** keep: 맞는 이름표, dropId: 다른 이름표에 있는 같은 사진 */
  onKeep: (keep: string, dropId: string) => void;
}) {
  if (pairs.length === 0) return null;
  const conflicts = pairs.filter((p) => p.conflict).length;
  const shown = pairs.slice(0, SHOWN);
  return (
    <div className="dup-pairs" role="group" aria-label={M.duplicatesList}>
      {conflicts > 0 && (
        <p className="small">
          <b>{M.duplicatesConflict(conflicts)}</b>
        </p>
      )}
      <ul className="small">
        {shown.map((p) => (
          <li key={p.copy.id}>
            {p.conflict ? (
              <>
                <span className="mono">{p.first.file}</span> ({p.first.label ?? M.pairUnlabeled}) ·{' '}
                <span className="mono">{p.copy.file}</span> ({p.copy.label ?? M.pairUnlabeled})
                <span className="acts">
                  {p.first.label && (
                    <Button
                      size="sm"
                      disabled={disabled}
                      aria-label={M.keepInAria(p.first.label, p.copy.label ?? M.pairUnlabeled)}
                      onClick={() => onKeep(p.first.label as string, p.copy.id)}
                    >
                      {M.keepIn(p.first.label)}
                    </Button>
                  )}
                  {p.copy.label && (
                    <Button
                      size="sm"
                      disabled={disabled}
                      aria-label={M.keepInAria(p.copy.label, p.first.label ?? M.pairUnlabeled)}
                      onClick={() => onKeep(p.copy.label as string, p.first.id)}
                    >
                      {M.keepIn(p.copy.label)}
                    </Button>
                  )}
                </span>
              </>
            ) : (
              <>
                <span className="mono">{p.first.file}</span> ·{' '}
                <span className="mono">{p.copy.file}</span> — {p.copy.label ?? M.pairUnlabeled}
              </>
            )}
          </li>
        ))}
      </ul>
      {total > shown.length && (
        <p className="small muted">{M.duplicatesMore(total - shown.length)}</p>
      )}
    </div>
  );
}
