import { Fragment, useContext, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Button } from '../../components/Button';
import { inspection } from '../../messages';
import { readError } from '../../messages.sfRun';
import { useAccount } from '../TeamSession';
import { target } from '../access/TodayQueue';
import { useUnsavedAnswers, type UnsavedAnswer } from '../access/unsavedAnswers';
import { usePressAfterMove } from './movedUnder';
import { Unsaved } from './unsaved';
import './run-read-error.css';

interface Group {
  names: string[];
  says: (count: number, names: string) => string;
  act: (name: string) => string;
  onAct: () => void;
  busy?: boolean;
}

/** 저장하지 못한 사진의 수와 앞 세 이름, 첫 사진을 여는 단추. 저장되었는지 모르는 사진은 따로 세고, 먼저 다시 읽게 한다. */
function Unstored({ groups }: { groups: Group[] }) {
  const line = useRef<HTMLDivElement>(null);
  usePressAfterMove(line, true);
  return (
    <div ref={line} className="unsaved-decisions small" role="status" data-keep-clear="">
      {groups
        .filter(({ names }) => names.length)
        .map(({ names, says, act, onAct, busy }) => (
          <Fragment key={act('')}>
            <span>{says(names.length, names.slice(0, 3).join(', '))}</span>
            <Button size="sm" disabled={busy} onClick={onAct}>
              {act(names[0]!)}
            </Button>
          </Fragment>
        ))}
    </div>
  );
}

const photoName = (id: number) => inspection.rowNo(id).replace(' ', '\u00a0');

export function UnsavedNotice({ open }: { open: (id: number) => void }) {
  const { failed } = useContext(Unsaved);
  const [busy, setBusy] = useState(false);
  const all = [...failed];
  const refused = all.flatMap(([id, one]) => (one.unknown ? [] : id));
  const unheard = all.flatMap(([id, one]) => (one.unknown ? { id, check: one.unknown.check } : []));
  return (
    <Unstored
      groups={[
        {
          names: unheard.map(({ id }) => photoName(id)),
          says: readError.unknown,
          act: readError.readAgain,
          busy,
          onAct: () => {
            setBusy(true);
            void unheard[0]!.check().finally(() => setBusy(false));
          },
        },
        {
          names: refused.map(photoName),
          says: readError.unsaved,
          act: readError.checkAgain,
          onAct: () => open(refused[0]!),
        },
      ]}
    />
  );
}

/** 오늘: 두 사람 확인에서 저장하지 못한 답의 사진. 답할 수 있으면 그 확인을, 아니면 그 검사의 사진을 연다. */
export function UnsavedAnswers({
  projects,
}: {
  projects: readonly { id: string; name: string }[];
}) {
  const navigate = useNavigate();
  const answers = useUnsavedAnswers(useAccount()?.username ?? '');
  const show = ({ projectId, item, run, photo, closed }: UnsavedAnswer) => {
    const to = target(projectId, item);
    if (to && !closed) return navigate(to.path, { state: to.state });
    navigate(`/p/${encodeURIComponent(projectId)}/operate/inspect/${encodeURIComponent(run)}`, {
      state: { review: true, photoId: String(photo) },
    });
  };
  // 사진을 열면 지금 기록을 읽으므로, 저장되었는지 모르는 답도 여는 것이 확인이다.
  const group = (unknown: boolean): Group => {
    const some = answers.filter((one) => !one.unknown === !unknown);
    return {
      names: some.map(({ projectId, photo }) =>
        `${projects.find((p) => p.id === projectId)?.name ?? ''} ${photoName(photo)}`.trim(),
      ),
      says: unknown ? readError.unknown : readError.unsaved,
      act: unknown ? readError.readAgain : readError.checkAgain,
      onAct: () => show(some[0]!),
    };
  };
  return <Unstored groups={[group(true), group(false)]} />;
}
