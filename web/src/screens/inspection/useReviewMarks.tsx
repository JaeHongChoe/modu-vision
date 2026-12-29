import { useCallback, useRef, useState } from 'react';
import type { InspectionRow } from '../../api';
import { inspection as M } from '../../messages';

/** O는 직전에 보이던 표시만 다시 켠다. 다른 사진으로 옮기면 테두리만 남는다. */
export function useReviewMarks(
  row: InspectionRow | undefined,
  map: boolean,
  mapOn: boolean,
  setMapOn: (on: boolean) => void,
) {
  const [photo, setPhoto] = useState(row?.id);
  const [lines, setLines] = useState(true);
  const [fill, setFill] = useState(false);
  const [failed, setFailed] = useState(false);
  const back = useRef<{ id: number | undefined; lines: boolean; paint: boolean } | null>(null);
  if (photo !== row?.id) {
    setPhoto(row?.id);
    setLines(true);
    setFill(false);
    setMapOn(false);
    setFailed(false);
  }
  const hasLines = !!(row?.boxes?.length || row?.regions?.length || row?.candidates?.length);
  const raster = !!row && !map && !!(row.overlayUrl || row.heatmapUrl || row.candidates);
  const hit = !!(
    row?.candidates?.length ||
    row?.regions?.some(
      (region) =>
        region.confidence == null || row.threshold == null || region.confidence >= row.threshold,
    ) ||
    (row?.heatmapUrl && row.score != null && row.threshold != null && row.score >= row.threshold)
  );
  const outlines = hasLines && lines;
  const painted = map ? mapOn : raster && hit && fill;
  const setPaint = useCallback(
    (on: boolean) => {
      setFailed(false);
      if (map) setMapOn(on);
      else setFill(on);
    },
    [map, setMapOn],
  );
  const toggle = useCallback(() => {
    if (outlines || painted) {
      back.current = { id: row?.id, lines: outlines, paint: painted };
      setLines(false);
      setPaint(false);
    } else {
      const last = back.current;
      setLines(last && last.id === row?.id ? last.lines : hasLines);
      setPaint(last && last.id === row?.id ? last.paint : !hasLines);
    }
  }, [outlines, painted, row?.id, setPaint, hasLines]);
  const clearPaint = useCallback(() => {
    back.current = null;
    setPaint(false);
  }, [setPaint]);
  const controls = (hasLines || raster) && (
    <div className="row small">
      {hasLines && (
        <label className="check">
          <input type="checkbox" checked={outlines} onChange={() => setLines(!lines)} />
          {M.overlayOn}
        </label>
      )}
      {raster && (
        <label className="check">
          <input
            type="checkbox"
            checked={painted}
            disabled={!hit}
            onChange={() => setPaint(!fill)}
          />
          {hit ? M.paintOn : M.paintEmpty}
        </label>
      )}
      {failed && painted && <span role="status">{M.paintFailed}</span>}
    </div>
  );
  return {
    outlines,
    painted,
    controls,
    onError: () => setFailed(true),
    toggle,
    clearPaint,
    available: hasLines || map || (raster && hit),
  };
}
