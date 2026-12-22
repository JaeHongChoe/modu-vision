import { ApiError, useSynthesisRecord, type SynthesisRecord } from '../../api';
import { Button } from '../../components/Button';
import { common } from '../../messages';
import { scorePercentText } from '../../domain/thresholdText';
import { Pill } from '../../components/Tag';
import { synthetic as M } from '../../messages.synthetic';

const n = (v: number | undefined) => (v === undefined ? '–' : v.toLocaleString('ko-KR'));

/**
 * 결함 생성으로 학습한 모델의 기록: 설정과 서버가 센 사진 수(양품, 실제 불량, 생성한 결함).
 * 생성한 결함은 실제 불량이나 이름표로 세지 않는다. 결함 생성을 쓰지 않은 모델에는 그리지 않는다.
 */
export function SynthesisRecordView({
  patch,
  projectId,
  modelId,
}: {
  patch: boolean;
  projectId: string;
  modelId: string;
}) {
  const rec = useSynthesisRecord(projectId, modelId, true);
  if (rec.isLoading)
    return (
      <p role="status" className="small muted">
        {M.recordLoading}
      </p>
    );
  if (rec.isError)
    return (
      <div className="row">
        <p role="alert" className="small">
          {rec.error instanceof ApiError ? rec.error.message : M.recordFailed}
        </p>
        <Button size="sm" onClick={() => void rec.refetch()}>
          {common.retry}
        </Button>
      </div>
    );
  return rec.data ? <RecordedSynthesis {...rec.data} patch={patch} /> : null;
}

export function RecordedSynthesis({
  synthesis: s,
  counts: c,
  failedCandidate = false,
  patch = false,
}: SynthesisRecord & { failedCandidate?: boolean; patch?: boolean }) {
  if (!s && !c) return null;
  const mode = s?.mode;
  const roi = s?.roiFraction;
  return (
    <section className="stack synthesis-record" aria-label={M.recordTitle}>
      <h3 className="h4">
        {M.recordTitle} <Pill tone="warn">{M.mark}</Pill>
      </h3>
      {patch && <p className="small">{M.patchRecordNote}</p>}
      <dl className="facts-list">
        <div className="contents">
          <dt>{M.recordModeLabel}</dt>
          <dd>{(mode && M.recordMode[mode]) ?? M.recordMissing}</dd>
        </div>
        {s?.targetClass && (
          <div className="contents">
            <dt>{patch ? M.patchRecordTarget : M.recordTarget}</dt>
            <dd>{s.targetClass}</dd>
          </div>
        )}
        {s?.kinds && (
          <div className="contents">
            <dt>{M.recordKinds}</dt>
            <dd>{s.kinds.map((k) => M.kinds[k] ?? k).join(', ')}</dd>
          </div>
        )}
        {s?.size?.length === 2 && s.size.every(Number.isFinite) && (
          <div className="contents">
            <dt>{M.recordSize}</dt>
            <dd>{s.size.join('~')}</dd>
          </div>
        )}
        {roi?.length === 4 && roi.every(Number.isFinite) && (
          <div className="contents">
            <dt>{M.recordArea}</dt>
            <dd>
              {roi.every((v, i) => v === (i < 2 ? 0 : 1))
                ? M.recordWhole
                : roi.map(scorePercentText).join(' · ')}
            </dd>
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
            <dd>{scorePercentText(s.realFraction)}</dd>
          </div>
        )}
        {mode === 'mixed' && s?.pasteFraction !== undefined && (
          <div className="contents">
            <dt>{M.recordPaste}</dt>
            <dd>{scorePercentText(s.pasteFraction)}</dd>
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
        <p className="small muted">{failedCandidate ? M.failedCounts : M.countsUnknown}</p>
      )}
      {mode === 'mixed' && <p className="small muted">{M.mixedNote}</p>}
      {mode === 'syntheticOnly' && <p className="small muted">{M.rule}</p>}
    </section>
  );
}
