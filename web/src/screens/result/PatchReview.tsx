import { useEffect, useMemo, useState } from 'react';
import {
  ApiError,
  useJudgePhoto,
  type PatchResultPhoto,
  type PatchResults,
  type Project,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { DropZone } from '../../components/DropZone';
import { pickFiles } from '../../components/files';
import { PageHeading } from '../../components/PageHeading';
import { PatchEvidence } from '../../components/PatchEvidence';
import { Pill } from '../../components/Tag';
import { VerdictBadge } from '../../components/VerdictBadge';
import { WarningBox } from '../../components/Warning';
import { TASKS } from '../../domain/tasks';
import { app, patch as M, result as R, verdictWord } from '../../messages';
import { usePageTitle } from '../../usePageTitle';
import { ApplyBar } from './ApplyBar';

const PAGE = 24;
const tone = { OK: 'ok', NG: 'bad', REVIEW: 'recheck' } as const;

/** 정렬: 불량인데 불합격이 아닌 사진(놓친 불량·재검) → 양품인데 불합격 → 나머지 */
const rank = (p: PatchResultPhoto): number =>
  p.defective && p.verdict === 'OK'
    ? 0
    : p.defective && p.verdict === 'REVIEW'
      ? 1
      : !p.defective && p.verdict === 'NG'
        ? 2
        : 3;

/**
 * 4. 확인하고 쓰기 — 실험용 패치 모델. 같은 모델 경로가 기존 결과와 다른 모양(family: 'patch')으로 답하므로
 * 따로 보인다. 점수와 판정, 기준, 기준 이상이면 불합격이라는 규칙을 말하고, 위치 후보는 새 사진 판정에서 보인다.
 */
export function PatchReview({ project, facts }: { project: Project; facts: PatchResults }) {
  usePageTitle(app.steps.result, project.name);
  const judge = useJudgePhoto(project.id);
  const judgedUrl = judge.data?.photo.url;
  useEffect(() => {
    if (judgedUrl?.startsWith('blob:')) return () => URL.revokeObjectURL(judgedUrl);
  }, [judgedUrl]);
  const [shown, setShown] = useState(PAGE);
  const sorted = useMemo(
    () => [...facts.photos].sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name)),
    [facts.photos],
  );
  const defects = facts.photos.filter((p) => p.defective);
  const good = facts.photos.filter((p) => !p.defective);
  const count = (list: PatchResultPhoto[], v: PatchResultPhoto['verdict']) =>
    list.filter((p) => p.verdict === v).length;
  const task = project.task;
  // 프로젝트의 사진(검출·분할)만 섬네일이 있다. 종류 분류의 결과에는 사진 칸을 두지 않는다.
  const hasThumbs = sorted.some((p) => p.thumbnailUrl);
  return (
    <section className="screen anomaly-review">
      <div className="verdict-hero">
        <div>
          <p className="eyebrow">{M.eyebrow(TASKS[task].title, project.name)}</p>
          <PageHeading>
            {M.title} <Pill tone="warn">{M.tag}</Pill>
          </PageHeading>
          <WarningBox tone="warn" title={M.tag} body={M.note} />
          <ul className="facts">
            {defects.length > 0 && (
              <li className={count(defects, 'OK') > 0 ? 'bad' : undefined}>
                {M.defectLine(defects.length, count(defects, 'NG'), count(defects, 'REVIEW'))}
              </li>
            )}
            {facts.missed > 0 && <li className="bad">{M.passedDefect(facts.missed)}</li>}
            {good.length > 0 && (
              <li>{M.goodLine(good.length, count(good, 'NG'), count(good, 'REVIEW'))}</li>
            )}
          </ul>
          <p className="small">
            {facts.usedForSelection ? M.basisVal(facts.total) : M.basisTest(facts.total)}
          </p>
          <p className="small">{M.thresholdLine(facts.threshold.toFixed(3))}</p>
          <p className="small muted">{M.noPassNote}</p>
          {facts.stale && <WarningBox tone="info" title={R.justDone} body={M.staleNote} />}
        </div>
        <div className="score">
          <span className="num">
            {count(defects, 'NG')} / {defects.length}
          </span>
          <span className="cap">
            {M.defectLine(defects.length, count(defects, 'NG'), count(defects, 'REVIEW'))}
          </span>
        </div>
      </div>

      <div className="s4-grid">
        <div className="stack">
          <div>
            <h2>
              {M.photosTitle} <span className="count">{facts.photos.length}</span>
            </h2>
            <p className="muted section-lead">{sorted.length === 0 ? M.noPhotos : M.photosLead}</p>
            {sorted.length > 0 && (
              <div className="table-scroll">
                <table className="data-table">
                  <caption className="sr">{M.tableCaption}</caption>
                  <thead>
                    <tr>
                      {hasThumbs && <th scope="col">{M.colPhoto}</th>}
                      <th scope="col">{M.colName}</th>
                      <th scope="col">{M.colTruth}</th>
                      <th scope="col">{M.colVerdict}</th>
                      <th scope="col" className="num">
                        {M.colScore}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {sorted.slice(0, shown).map((p, i) => (
                      <tr key={`${p.name}:${i}`}>
                        {hasThumbs && (
                          <td className="run-thumb-cell">
                            {p.thumbnailUrl ? (
                              <img
                                className="run-thumb"
                                src={p.thumbnailUrl}
                                alt=""
                                loading="lazy"
                                width={64}
                                height={64}
                              />
                            ) : (
                              <span className="run-thumb run-thumb-empty">–</span>
                            )}
                          </td>
                        )}
                        <th scope="row" className="mono">
                          {p.name}
                          <span className="small muted">
                            {' '}
                            · {p.split === 'test' ? M.splitTest : M.splitVal}
                          </span>
                        </th>
                        <td>{p.truth ?? (p.defective ? M.truthDefect : M.truthGood)}</td>
                        <td>
                          <VerdictBadge tone={tone[p.verdict]}>
                            {verdictWord[p.verdict]}
                          </VerdictBadge>
                        </td>
                        <td className="num mono">
                          {p.score === null ? M.scoreNone : p.score.toFixed(3)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {sorted.length > shown && (
              <div className="bin-more">
                <span className="small muted">{M.shown(shown, sorted.length)}</span>
                <Button size="sm" onClick={() => setShown(sorted.length)}>
                  {M.showAll(sorted.length)}
                </Button>
              </div>
            )}
            <p className="small muted">{M.evidenceHere}</p>
          </div>
        </div>
        <div className="s4-side">
          <Card pad className="stack">
            <h2>{M.judgeTitle}</h2>
            <DropZone
              id="patchdrop"
              onFiles={(files) => files[0] && judge.mutate({ file: files[0] })}
            >
              <p>
                <b>{R.testerDrop}</b>
              </p>
              <p className="muted small">{R.testerNote}</p>
              <Button
                size="sm"
                disabled={judge.isPending}
                onClick={() =>
                  void pickFiles({ directory: false }).then(
                    (files) => files[0] && judge.mutate({ file: files[0] }),
                  )
                }
              >
                {R.testerPick}
              </Button>
            </DropZone>
            <div aria-live="polite">
              {judge.isPending && <p>{R.judging}</p>}
              {judge.isError && (
                <p role="alert">
                  {judge.error instanceof ApiError ? judge.error.message : R.judgeFailed}
                </p>
              )}
              {!judge.isPending && judge.data?.patch && (
                <div className="stack">
                  <div className="row">
                    <VerdictBadge tone={judge.data.tone}>{judge.data.verdict}</VerdictBadge>
                    {judge.data.seconds !== null && (
                      <span className="small muted">{R.seconds(judge.data.seconds)}</span>
                    )}
                  </div>
                  {judge.data.reason && <p className="judge-reason">{judge.data.reason}</p>}
                  <PatchEvidence
                    src={judge.data.photo.url}
                    alt={judge.data.photo.file}
                    width={judge.data.patch.width}
                    height={judge.data.patch.height}
                    candidates={judge.data.patch.candidates}
                    heatmapOverlay={judge.data.patch.heatmapOverlay}
                    score={judge.data.patch.score}
                    threshold={judge.data.patch.threshold}
                    showNote={false}
                  />
                </div>
              )}
            </div>
          </Card>
        </div>
      </div>
      <ApplyBar projectId={project.id} task={project.task} />
    </section>
  );
}
