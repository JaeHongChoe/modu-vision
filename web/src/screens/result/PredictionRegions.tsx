import { useMemo, useState } from 'react';
import type { SegmentationRegion } from '../../api/segmentation';
import { Button } from '../../components/Button';
import { segResult as M } from '../../messages';

const PAGE = 20;

/** 사진 판정은 영역별 최고 확률 중 가장 높은 값을 사용한다. 같은 값은 원래 순서를 유지한다. */
export function PredictionRegions({
  regions,
  selected,
  onSelect,
}: {
  regions: readonly SegmentationRegion[];
  selected: SegmentationRegion | null;
  onSelect: (region: SegmentationRegion | null) => void;
}) {
  const ordered = useMemo(
    () => [...regions].sort((a, b) => (b.confidence ?? -1) - (a.confidence ?? -1)),
    [regions],
  );
  const [start, setStart] = useState(0);
  function move(to: number) {
    onSelect(null);
    setStart(to);
  }
  if (!ordered.length) return null;
  return (
    <div className="detection-candidates">
      <p className="small muted">{M.regionGuide}</p>
      <ul key={start} aria-label={M.regionList}>
        {ordered.slice(start, start + PAGE).map((r, index) => (
          <li key={index}>
            <Button
              size="sm"
              aria-pressed={selected === r}
              onClick={() => onSelect(selected === r ? null : r)}
            >
              <b className="num">{start + index + 1}</b>{' '}
              <span>{M.judgeRegion(r.cls, r.confidence, r.area)}</span>
            </Button>
          </li>
        ))}
      </ul>
      {ordered.length > PAGE && (
        <div className="pager">
          <Button size="sm" disabled={!start} onClick={() => move(start - PAGE)}>
            {M.previousRegions}
          </Button>
          <span role="status" className="small">
            {M.regionRange(start + 1, Math.min(start + PAGE, ordered.length), ordered.length)}
          </span>
          <Button
            size="sm"
            disabled={start + PAGE >= ordered.length}
            onClick={() => move(start + PAGE)}
          >
            {M.nextRegions}
          </Button>
        </div>
      )}
    </div>
  );
}
