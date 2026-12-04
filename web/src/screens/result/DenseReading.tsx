import type { DenseReading, ReadingItem } from '../../domain/denseReading';
import { weak as W } from '../../messages.weak';

/**
 * 검출·영역 분할 결과의 10초 읽기: 믿을 수 있는 것, 믿기 어려운 것, 다음 할 일 하나.
 * 제목은 화면이 따로 둔다. 숫자는 서버의 검증 재현율(validationRecall)과 사전 학습 기록(pretrainedWeights)이다.
 */
export function DenseReadingView({ reading: d, unit }: { reading: DenseReading; unit: string }) {
  const line = (item: ReadingItem, noisy: boolean) =>
    item.kind === 'photo'
      ? W.item.photo(item.hit, item.total)
      : item.kind === 'object'
        ? W.item.object(item.hit, item.total, unit)
        : W.item.falseMarks(item.count, unit, noisy);
  return (
    <div className="dense-reading" data-testid="dense-reading">
      <div className="dense-columns">
        <div className="dense-col is-reliable">
          <h2 className="dense-title">{W.reliableTitle}</h2>
          {d.reliable.length > 0 ? (
            <ul>
              {d.reliable.map((item) => (
                <li key={item.kind}>{line(item, false)}</li>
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
                <li key={item.kind}>{line(item, true)}</li>
              ))}
            </ul>
          ) : (
            <p className="muted">{W.none}</p>
          )}
        </div>
      </div>
      {d.pretrained && <p className="small muted">{W.pretrainedFact[d.pretrained]}</p>}
      {d.next && (
        <p className="weak-next">
          <strong>{W.nextTitle}</strong> {W.next[d.next]}
        </p>
      )}
    </div>
  );
}
