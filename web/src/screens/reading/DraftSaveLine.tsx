import { Button } from '../../components/Button';
import type { ReadingDraft } from '../../domain/reading';
import { saveState as S } from '../../messages.editor';
import { readingDraftSync as RS } from '../../messages.editorFrame';
import { reading as M } from '../../messages.reading';
import { clockText } from '../data/useBoxEdits';
import type { DraftSync } from './useDraft';

/**
 * 영역 초안의 저장 상태: 서버에 저장됨(다른 PC에서도 보임), 저장 중, 이 브라우저에만 있음, 어디에도 없음(다시 저장),
 * 서버의 초안과 달라 사람이 고를 때까지 기다림
 */
export function DraftSaveLine({
  draft,
  sync,
  retry,
  choose,
}: {
  draft: ReadingDraft;
  sync: DraftSync;
  retry: () => void;
  choose: (which: 'mine' | 'server') => void;
}) {
  const time = (at: number | null) => (at ? clockText(new Date(at)) : '');
  const lost = 'kept' in sync && !sync.kept;
  const waits = lost || sync.state === 'failed' || sync.state === 'choose';
  const again = sync.state === 'failed' || (sync.state === 'local' && sync.again);
  return (
    <div className={`save-line small${waits ? '' : ' muted'}`}>
      <p role={waits ? 'alert' : 'status'}>
        {sync.state === 'saving' && RS.saving}
        {sync.state === 'saved' &&
          (sync.moved
            ? RS.moved
            : `${sync.at ? RS.saved(time(sync.at)) : ''} ${RS.savedNote}`.trim())}
        {sync.state === 'local' &&
          (lost
            ? RS.lost
            : sync.at
              ? `${S.browserOnly(time(sync.at))} ${S.browserOnlyNote}`
              : M.data.draftNote)}
        {sync.state === 'failed' && (lost ? RS.lost : RS.failed)}
        {sync.state === 'choose' &&
          `${RS.choose(draft.regions.length, sync.server.regions.length)}${lost ? ` ${RS.chooseLost}` : ''}`}
      </p>
      {again && (
        <Button size="sm" onClick={retry}>
          {RS.retry}
        </Button>
      )}
      {sync.state === 'choose' && (
        <>
          <Button size="sm" onClick={() => choose('mine')}>
            {RS.useMine}
          </Button>
          <Button size="sm" onClick={() => choose('server')}>
            {RS.useServer}
          </Button>
        </>
      )}
    </div>
  );
}
