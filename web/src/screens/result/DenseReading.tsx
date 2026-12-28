import { useCanAdminister } from '../../api';
import type { DenseReading, ReadingItem } from '../../domain/denseReading';
import { pretrainedPath as P } from '../../messages.adminSetup';
import { server } from '../../messages';
import { weak as W } from '../../messages.weak';

/**
 * 검출·영역 분할 결과의 10초 읽기: 검증에서 확인한 점, 추가로 확인할 점, 다음 할 일 하나.
 * 제목은 화면이 따로 둔다. 숫자는 서버의 검증 재현율(validationRecall)과 사전 학습 기록(pretrainedWeights)이다.
 */
export function DenseReadingView({ reading: d, unit }: { reading: DenseReading; unit: string }) {
  const admin = useCanAdminister();
  if (d.next === 'boxLimit')
    return (
      <div className="dense-reading" data-testid="dense-reading">
        <p>{W.limited}</p>
        {d.pretrained && <p className="small muted">{W.pretrainedFact[d.pretrained]}</p>}
        <p className="weak-next">
          <strong>{W.nextTitle}</strong> {W.next.boxLimit}
        </p>
      </div>
    );
  const split = server.splitWord(d.split);
  const causeInTitle = d.weak && !d.recall && d.pretrained !== 'used';
  const line = (item: ReadingItem) =>
    item.kind === 'photo'
      ? W.item.photo(item.hit, item.total, split)
      : item.kind === 'object'
        ? W.item.object(item.hit, item.total, unit)
        : item.kind === 'noGood'
          ? W.item.noGood(split)
          : W.item.falseMarks(item.count, unit, item.noisy);
  return (
    <div className="dense-reading" data-testid="dense-reading">
      {d.photo && d.photo.hit * 2 < d.photo.total && <p>{W.unreliableLocation}</p>}
      <div className="dense-columns">
        <div className="dense-col is-reliable">
          <h2 className="dense-title">{W.reliableTitle(split)}</h2>
          {d.reliable.length > 0 ? (
            <ul>
              {d.reliable.map((item) => (
                <li key={item.kind}>{line(item)}</li>
              ))}
            </ul>
          ) : (
            <p className="muted">{W.none}</p>
          )}
        </div>
        <div className="dense-col is-unreliable">
          <h2 className="dense-title">{W.unreliableTitle}</h2>
          {d.unreliable.length > 0 ? (
            <ul>
              {d.unreliable.map((item) => (
                <li key={item.kind}>{line(item)}</li>
              ))}
            </ul>
          ) : (
            <p className="muted">{W.verify}</p>
          )}
        </div>
      </div>
      {!causeInTitle && d.pretrained && (
        <p className="small muted">{W.pretrainedFact[d.pretrained]}</p>
      )}
      {d.next && (
        <p className="weak-next">
          <strong>{W.nextTitle}</strong>{' '}
          {d.next === 'pretrainedServer' && !admin ? P.serverAfter : W.next[d.next]}
        </p>
      )}
    </div>
  );
}
