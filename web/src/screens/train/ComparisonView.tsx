import {
  useSetActiveModel,
  ApiError,
  type CatalogueModel,
  type CandidateValidation,
  type ModelComparison,
  type ModelListItem,
  type Project,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { Pill } from '../../components/Tag';
import { useToast } from '../../components/Toast';
import { WarningBox } from '../../components/Warning';
import { modelName } from '../../domain/modelNames';
import { differenceFrom, megabytes, reviewShare, sortComparison } from '../../domain/training';
import { training as M } from '../../messages';
import { record as R } from '../../messages.record';

/**
 * 모델 나란히 보기. 미검(불량을 합격으로 판정)을 첫 칸에 두고, 과검·재검·시간·크기를 이어 보인다.
 * 검증 사진 숫자(모델을 고르는 데 쓰임)와 시험 사진 숫자(고르는 데 쓰지 않음)를 문장과 표지로 구별한다.
 */
export function ComparisonView({
  project,
  comparison: c,
  items,
  catalogue,
  activeModelId,
  onClose,
}: {
  project: Project;
  comparison: ModelComparison;
  items: ModelListItem[];
  catalogue: CatalogueModel[] | undefined;
  activeModelId: string | null;
  onClose: () => void;
}) {
  const toast = useToast();
  const setActive = useSetActiveModel(project.id);
  const rows = sortComparison(c.models);
  const showWrong = rows.some((r) => r.wrong !== null);
  const showInspection = rows.some((r) => r.missed !== null);
  // 정답 이름표가 모델마다 다른 사진이 있으면 서버가 우열을 막는다: 가장 나은 표시와 차이를 숨긴다.
  const ranked = c.rankingAllowed !== false;
  const best = ranked ? rows[0]?.modelId : undefined;
  const basis =
    c.differentLabelPhotos && c.differentLabelPhotos > 0
      ? R.compare.differentLabels(c.differentLabelPhotos)
      : c.comparability === 'same_manifest'
        ? R.compare.sameManifest
        : c.comparability === 'same_photos'
          ? R.compare.samePhotos
          : null;
  // 같은 사진으로 판정했는지는 서버가 준 모델별 사진 수와 사진 목록 확인값으로만 말한다.
  const sameSet =
    c.photoIdsHash !== undefined &&
    rows.every(
      (r) =>
        (r.total ?? c.total) === c.total && (r.photoIdsHash ?? c.photoIdsHash) === c.photoIdsHash,
    );
  const totals = rows.map((r) => `${r.total ?? c.total}장`).join(' · ');
  const name = (id: string) => modelName(items.find((i) => i.id === id)?.model, catalogue);
  // 차이는 사용 중인 모델이 비교에 들어 있을 때만 참고로 보인다.
  const base = ranked ? rows.find((r) => r.modelId === activeModelId) : undefined;
  const diff = (
    row: CandidateValidation,
    pick: (m: CandidateValidation) => number | null,
  ): string | null => {
    const value = pick(row);
    if (!base || row.modelId === base.modelId || value === null) return null;
    const d = differenceFrom(value, pick(base));
    if (d === null) return null;
    return d === 0 ? M.diffSame : d < 0 ? M.diffLess(-d) : M.diffMore(d);
  };
  return (
    <Card pad className="stack comparison">
      <div className="row between">
        <h3>
          {M.compareTitle}{' '}
          <Pill tone={c.usedForSelection ? 'warn' : 'ok'}>
            {c.usedForSelection ? M.badgeVal : M.badgeTest}
          </Pill>
        </h3>
        <Button size="sm" onClick={onClose}>
          {M.compareClose}
        </Button>
      </div>
      <WarningBox
        tone={c.usedForSelection ? 'warn' : 'info'}
        title={c.usedForSelection ? M.bannerVal : M.bannerTest}
        body={
          c.usedForSelection
            ? M.compareSplitVal(c.total)
            : `${M.compareSplitTest(c.total)} ${M.compareAfterChoice}`
        }
      />
      {basis && (
        <p className={ranked ? 'small' : 'small warn-text'} role="note">
          {basis}
        </p>
      )}
      {c.usedForPassPolicy && !c.usedForSelection && <p className="small">{M.comparePolicy}</p>}
      {c.photoIdsHash === undefined ? (
        <p className="small muted">{M.compareNoHash}</p>
      ) : sameSet ? (
        <p className="small muted">{M.compareSameSet(c.total)}</p>
      ) : (
        <WarningBox tone="warn" title={M.compareDifferentSet(totals)} body="" />
      )}
      <p className="small muted">
        {M.compareOwn(c.total)} {ranked ? M.compareOrder : ''}
      </p>
      {base && rows.length > 1 && <p className="small muted">{M.diffBaseNote}</p>}
      <div className="table-scroll">
        <table className="data-table">
          <caption className="sr">{M.compareCaption}</caption>
          <thead>
            <tr>
              <th scope="col">{M.colModel}</th>
              {showInspection && (
                <th scope="col" className="num">
                  {M.colMissed}
                </th>
              )}
              {showInspection && (
                <th scope="col" className="num">
                  {M.colFalse}
                </th>
              )}
              <th scope="col" className="num">
                {M.colReview}
              </th>
              {showWrong && (
                <th scope="col" className="num">
                  {M.colWrong}
                </th>
              )}
              <th scope="col" className="num">
                {M.colMs}
              </th>
              <th scope="col" className="num">
                {M.colSize}
              </th>
              <th scope="col" />
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const share = reviewShare(r.review, r.total ?? c.total);
              return (
                <tr key={r.modelId} className={r.modelId === best ? 'best' : undefined}>
                  <th scope="row">
                    {name(r.modelId).primary}
                    <br />
                    <span className="small muted mono">
                      {name(r.modelId).secondary ? `${name(r.modelId).secondary} · ` : ''}
                      {r.modelId.slice(-8)}
                    </span>
                    {r.modelId === best && (
                      <>
                        {' '}
                        <Pill tone="ok">{M.rowBest}</Pill>
                      </>
                    )}
                  </th>
                  {showInspection && (
                    <Count value={r.missed} miss diff={diff(r, (m) => m.missed)} />
                  )}
                  {showInspection && (
                    <Count value={r.falseRejects} diff={diff(r, (m) => m.falseRejects)} />
                  )}
                  <Count
                    value={r.review}
                    note={M.reviewShareNote(share)}
                    diff={diff(r, (m) => m.review)}
                  />
                  {showWrong && <Count value={r.wrong} diff={diff(r, (m) => m.wrong)} />}
                  <td className="num">
                    {r.msPerPhoto === null ? M.msNone : M.msValue(r.msPerPhoto)}
                  </td>
                  <td className="num">{megabytes(r.sizeBytes)}</td>
                  <td>
                    {r.modelId === activeModelId ? (
                      <Pill tone="ok">{M.inUse}</Pill>
                    ) : (
                      <Button
                        size="sm"
                        disabled={setActive.isPending}
                        onClick={() =>
                          setActive.mutate(r.modelId, {
                            onSuccess: () => toast(M.activeSet),
                            onError: (e) =>
                              toast(e instanceof ApiError ? e.message : M.activeFailed),
                          })
                        }
                      >
                        {M.chooseThis}
                      </Button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {rows.some((r) => reviewShare(r.review, c.total) >= 50) && (
        <p className="small">{M.reviewMostly}</p>
      )}
      <p className="small muted">{M.timeNote}</p>
    </Card>
  );
}

/** 모델 자신의 개수(큰 숫자, 0 이상)와, 있으면 사용 중인 모델과의 차이(작은 참고 글자) */
function Count({
  value,
  miss,
  note,
  diff,
}: {
  value: number | null;
  miss?: boolean;
  note?: string;
  diff: string | null;
}) {
  return (
    <td className={`num${miss && value ? ' miss' : ''}`}>
      {value === null ? '–' : M.countOf(value)}
      {note && (
        <>
          <br />
          <span className="small muted">{note}</span>
        </>
      )}
      {diff && (
        <>
          <br />
          <span className="small muted diff">{diff}</span>
        </>
      )}
    </td>
  );
}
