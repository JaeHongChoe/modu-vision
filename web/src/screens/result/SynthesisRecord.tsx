import { ApiError, useSynthesisRecord } from '../../api';
import { Pill } from '../../components/Tag';
import { synthetic as M } from '../../messages.synthetic';

const n = (v: number | undefined) => (v === undefined ? '–' : v.toLocaleString('ko-KR'));

/**
 * 결함 생성으로 학습한 모델의 기록: 설정과 서버가 센 사진 수(양품, 실제 불량, 생성한 결함).
 * 생성한 결함은 실제 불량이나 이름표로 세지 않는다. 결함 생성을 쓰지 않은 모델에는 그리지 않는다.
 */
export function SynthesisRecordView({
  projectId,
  modelId,
}: {
  projectId: string;
  modelId: string;
}) {
  const rec = useSynthesisRecord(projectId, modelId, true);
  if (rec.isPending) return null;
  if (rec.isError)
    return (
      <p role="alert" className="small">
        {rec.error instanceof ApiError ? rec.error.message : M.recordFailed}
      </p>
    );
  const { synthesis: s, counts: c } = rec.data;
  if (!s && !c) return null;
  const mode = s?.mode ?? 'syntheticOnly';
  return (
    <section className="stack synthesis-record" aria-label={M.recordTitle}>
      <h3 className="h4">
        {M.recordTitle} <Pill tone="warn">{M.mark}</Pill>
      </h3>
      <dl className="facts-list">
        <div className="contents">
          <dt>{M.recordModeLabel}</dt>
          <dd>{M.recordMode[mode] ?? mode}</dd>
        </div>
        {s?.kinds && (
          <div className="contents">
            <dt>{M.recordKinds}</dt>
            <dd>{s.kinds.map((k) => M.kinds[k] ?? k).join(', ')}</dd>
          </div>
        )}
        {s?.syntheticPerGood !== undefined && (
          <div className="contents">
            <dt>{M.recordPerGood}</dt>
            <dd>{s.syntheticPerGood}</dd>
          </div>
        )}
        {mode === 'mixed' && s?.realFraction !== undefined && (
          <div className="contents">
            <dt>{M.recordReal}</dt>
            <dd>{s.realFraction}</dd>
          </div>
        )}
        {mode === 'mixed' && s?.pasteFraction !== undefined && (
          <div className="contents">
            <dt>{M.recordPaste}</dt>
            <dd>{s.pasteFraction}</dd>
          </div>
        )}
      </dl>
      {c ? (
        <>
          <h4 className="h4">{M.countsTitle}</h4>
          <p className="small muted">{M.countsLead}</p>
          <dl className="facts-list">
            <div className="contents">
              <dt>{M.good}</dt>
              <dd>
                {n(c.goodPhotos)}
                {M.unit.photos}
              </dd>
            </div>
            <div className="contents">
              <dt>{M.realDefects}</dt>
              <dd>
                {n(c.realDefectPhotos)}
                {M.unit.photos}
                {c.realDefectRegions !== undefined &&
                  ` · ${M.regions} ${n(c.realDefectRegions)}${M.unit.defects}`}
                {c.realDefectPhotosWithoutRegions
                  ? ` · ${M.noRegions} ${n(c.realDefectPhotosWithoutRegions)}${M.unit.photos}`
                  : ''}
              </dd>
            </div>
            <div className="contents">
              <dt>{M.synthDefects}</dt>
              <dd>
                {n(c.syntheticDefects)}
                {M.unit.defects} ({M.pastedOf} {n(c.pastedDefects)}
                {M.unit.defects})
              </dd>
            </div>
          </dl>
          <p className="small muted">{M.countsNote}</p>
        </>
      ) : (
        <p className="small muted">{M.countsUnknown}</p>
      )}
      <p className="small muted">{M.rule}</p>
    </section>
  );
}
