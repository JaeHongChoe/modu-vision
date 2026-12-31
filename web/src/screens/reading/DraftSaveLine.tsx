import { Button } from '../../components/Button';
import { Segmented } from '../../components/Segmented';
import { readingDraftSync as RS } from '../../messages.editorFrame';
import { clockText } from '../data/useBoxEdits';
import { formatDay } from '../../domain/format';
import type { DraftQuestion, DraftSync, Side } from './windowDraft';

const KEPT_NOTICE_MS = 7 * 24 * 60 * 60 * 1000;

/** 영역 초안의 저장 상태 한 줄. ‘사진과 이름표’와 ‘학습’이 함께 쓴다 */
export function DraftSaveLine({
  sync,
  retry,
  choose,
  show,
}: {
  sync: DraftSync;
  retry: () => void;
  choose: (side: Side) => void;
  show: (side: Side) => void;
}) {
  const { state, question } = sync;
  const calm = state === 'reading' || state === 'saved' || (state === 'saving' && sync.held);
  const again =
    state === 'unread'
      ? RS.readAgain
      : state === 'failed' || state === 'rejected'
        ? RS.retry
        : null;
  return (
    <div className={`save-line small${calm ? ' muted' : ''}${question ? ' save-question' : ''}`}>
      <p role={calm ? 'status' : 'alert'}>{text(sync)}</p>
      {again && (
        <Button size="sm" onClick={retry}>
          {again}
        </Button>
      )}
      {question && <Choice question={question} locked={sync.closing} choose={choose} show={show} />}
    </div>
  );
}

function text(sync: DraftSync): string {
  const { state, question: q, expiresAt } = sync;
  const lines: string[] = [];
  if (q) {
    const { differs, alone } = RS.origin[q.from];
    lines.push(q.expired ? RS.expired : q.server ? differs : alone);
    if (q.server) lines.push(RS.differs(q.differs.map((part) => RS.parts[part])));
    if (q.changed) lines.push(RS.changed);
    if (q.unread) lines.push(RS.serverUnread);
    lines.push(q.server ? RS.choose : RS.chooseAlone);
    if (sync.unsent) lines.push(RS.closeUnanswered);
  } else if (state === 'saved') {
    if (sync.at) lines.push(RS.saved(clockText(new Date(sync.at))));
    const until = expiresAt ? Date.parse(expiresAt) : NaN;
    lines.push(
      until - Date.now() < KEPT_NOTICE_MS ? RS.keptUntil(formatDay(new Date(until))) : RS.savedNote,
    );
  } else if (state === 'rejected') lines.push(RS.rejected(sync.reason));
  else if (state === 'failed' || state === 'unread')
    lines.push(RS[state], sync.manual ? RS.byHand[state] : RS.byItself);
  else if (state !== 'question') lines.push(RS[state]);
  if (sync.unsent && (state === 'reading' || state === 'unread')) lines.push(RS.waiting);
  if (sync.gone) lines.unshift(RS.gone);
  if (sync.unsent && !sync.held) lines.push(RS.notHeld);
  return lines.join(' ');
}

function Choice({
  question: q,
  locked,
  choose,
  show,
}: {
  question: DraftQuestion;
  locked: boolean;
  choose: (side: Side) => void;
  show: (side: Side) => void;
}) {
  const { side, use } = RS.origin[q.from];
  // 새로 읽는 동안에 누른 것은 아직 보지 못한 초안에 대한 답이 된다
  const wait = q.busy || locked;
  return (
    <div className="row">
      {q.server && (
        <Segmented
          label={RS.sides}
          value={q.side}
          options={[
            { value: 'mine', label: side(q.mine.regions.length) },
            { value: 'server', label: RS.server(q.server.regions.length) },
          ]}
          onChange={show}
        />
      )}
      <Button size="sm" disabled={wait} onClick={() => choose('mine')}>
        {use}
      </Button>
      <Button size="sm" disabled={wait} onClick={() => choose('server')}>
        {q.server ? RS.useServer : RS.discard}
      </Button>
    </div>
  );
}
