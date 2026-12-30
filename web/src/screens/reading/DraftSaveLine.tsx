import { Button } from '../../components/Button';
import type { ReadingDraft } from '../../domain/reading';
import { saveState as S } from '../../messages.editor';
import { readingDraftSync as RS } from '../../messages.editorFrame';
import { reading as M } from '../../messages.reading';
import { clockText } from '../data/useBoxEdits';
import type { DraftChoice, DraftSync } from './useDraft';

/**
 * 영역 초안의 저장 상태: 서버에 저장됨(다른 PC에서도 보임), 저장 중, 이 브라우저에만 있음, 어디에도 없음(다시 저장),
 * 서버나 다른 창의 초안과 달라 사람이 고를 때까지 기다림. 이 화면에만 있는 내용은 저장하는 동안에도 그렇게 알린다.
 */
export function DraftSaveLine({
  draft,
  sync,
  retry,
  choose,
  view,
}: {
  draft: ReadingDraft;
  sync: DraftSync;
  retry: () => void;
  choose: (which: 'mine' | 'server') => void;
  /** 남아 있는 다른 초안을 화면에 놓는다. 지우는 것은 없다 */
  view?: (index: number) => void;
}) {
  const time = (at: number | null) => (at ? clockText(new Date(at)) : '');
  const lost = sync.kept === false;
  const waits = lost || sync.state === 'failed' || sync.state === 'choose';
  const again = sync.state === 'failed' || (sync.state === 'local' && sync.again);
  const question = ({ server, others }: DraftChoice) =>
    others.length > 0
      ? RS.chooseOthers(
          draft.regions.length,
          others.map((d) => d.regions.length),
          server && server.regions.length,
        )
      : RS.choose(draft.regions.length, server?.regions.length ?? 0);
  return (
    <div className={`save-line small${waits ? '' : ' muted'}`}>
      <p role={waits ? 'alert' : 'status'}>
        {sync.state === 'loading' && lost && RS.loadingOnlyHere}
        {sync.state === 'saving' && (lost ? RS.savingOnlyHere : RS.saving)}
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
        {sync.state === 'choose' && question(sync)}
        {sync.state === 'choose' && lost && ` ${RS.chooseLost}`}
      </p>
      {again && (
        <Button size="sm" onClick={retry}>
          {RS.retry}
        </Button>
      )}
      {sync.state === 'choose' && (
        <>
          {sync.others.map((_, i) => (
            <Button key={i} size="sm" onClick={() => view?.(i)}>
              {RS.viewOther(i + 1, sync.others.length)}
            </Button>
          ))}
          <Button size="sm" onClick={() => choose('mine')}>
            {RS.useMine}
          </Button>
          {sync.server && (
            <Button size="sm" onClick={() => choose('server')}>
              {RS.useServer}
            </Button>
          )}
        </>
      )}
    </div>
  );
}
