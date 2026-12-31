import { useContext, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { Button } from '../../components/Button';
import { inspection } from '../../messages';
import { readError } from '../../messages.sfRun';
import { useAccount } from '../TeamSession';
import { target } from '../access/TodayQueue';
import { useUnsavedAnswers } from '../access/unsavedAnswers';
import { usePressAfterMove } from './movedUnder';
import { Unsaved } from './unsaved';
import './run-read-error.css';

/** 저장하지 못한 사진의 수와 앞 세 이름, 첫 사진을 여는 단추 */
function Unstored({ names, open }: { names: string[]; open: () => void }) {
  const line = useRef<HTMLDivElement>(null);
  usePressAfterMove(line, true);
  return (
    <div ref={line} className="unsaved-decisions small" role="status" data-keep-clear="">
      {names[0] !== undefined && (
        <>
          <span>{readError.unsaved(names.length, names.slice(0, 3).join(', '))}</span>
          <Button size="sm" onClick={open}>
            {readError.checkAgain(names[0])}
          </Button>
        </>
      )}
    </div>
  );
}

const photoName = (id: number) => inspection.rowNo(id).replace(' ', '\u00a0');

export function UnsavedNotice({ open }: { open: (id: number) => void }) {
  const { failed } = useContext(Unsaved);
  const ids = [...failed.keys()];
  return <Unstored names={ids.map(photoName)} open={() => open(ids[0]!)} />;
}

/** 오늘: 두 사람 확인에서 저장하지 못한 답의 사진. 답할 수 있으면 그 확인을, 아니면 그 검사의 사진을 연다. */
export function UnsavedAnswers({
  projects,
}: {
  projects: readonly { id: string; name: string }[];
}) {
  const navigate = useNavigate();
  const answers = useUnsavedAnswers(useAccount()?.username ?? '');
  const names = answers.map(({ projectId, photo }) =>
    `${projects.find((p) => p.id === projectId)?.name ?? ''} ${photoName(photo)}`.trim(),
  );
  return (
    <Unstored
      names={names}
      open={() => {
        const { projectId, item, run, photo, closed } = answers[0]!;
        const to = target(projectId, item);
        if (to && !closed) return navigate(to.path, { state: to.state });
        navigate(`/p/${encodeURIComponent(projectId)}/operate/inspect/${encodeURIComponent(run)}`, {
          state: { review: true, photoId: String(photo) },
        });
      }}
    />
  );
}
