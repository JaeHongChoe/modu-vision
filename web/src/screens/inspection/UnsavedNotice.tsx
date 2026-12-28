import { useContext, useRef } from 'react';
import { Button } from '../../components/Button';
import { inspection } from '../../messages';
import { readError } from '../../messages.sfRun';
import { usePressAfterMove } from './movedUnder';
import { Unsaved } from './unsaved';

export function UnsavedNotice({ open }: { open: (id: number) => void }) {
  const { failed } = useContext(Unsaved);
  const ids = [...failed.keys()];
  const first = ids[0];
  const names = ids
    .slice(0, 3)
    .map((id) => inspection.rowNo(id).replace(' ', '\u00a0'))
    .join(', ');
  const line = useRef<HTMLDivElement>(null);
  usePressAfterMove(line);
  return (
    <div ref={line} className="unsaved-decisions small" role="status" data-keep-clear="">
      {first !== undefined && (
        <>
          <span>{readError.unsaved(ids.length, names)}</span>
          <Button size="sm" onClick={() => open(first)}>
            {readError.checkAgain(inspection.rowNo(first))}
          </Button>
        </>
      )}
    </div>
  );
}
