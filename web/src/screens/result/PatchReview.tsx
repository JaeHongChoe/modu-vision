import { JudgeError } from './JudgeError';
import { useResultModel } from './useResultModel';
import { useEffect, useMemo, useState } from 'react';
import { useJudgePhoto, type PatchResultPhoto, type PatchResults, type Project } from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { DropZone } from '../../components/DropZone';
import { pickFiles } from '../../components/files';
import { PageHeading } from '../../components/PageHeading';
import { PatchEvidence } from '../../components/PatchEvidence';
import { patchScore, patchThreshold } from '../../domain/patchScore';
import { JudgmentNotice } from './JudgmentPhoto';
import { VerdictBadge } from '../../components/VerdictBadge';
import { WarningBox } from '../../components/Warning';
import { TASKS } from '../../domain/tasks';
import { app, patch as M, result as R, verdictWord } from '../../messages';
import { usePageTitle } from '../../usePageTitle';
import { ApplyBar } from './ApplyBar';
import { PatchPhotos, PatchThumbnail } from './PatchPhotos';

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
 * 저장된 평가와 새 사진 판정을 나누고 위치 후보와 사진 점수를 따로 표시한다.
 */
export function PatchReview({ project, facts }: { project: Project; facts: PatchResults }) {
  usePageTitle(app.steps.result, project.name);
  const judge = useJudgePhoto(project.id, useResultModel(project).choice);
  const judgedUrl = judge.data?.photo.url;
  useEffect(() => {
    if (judgedUrl?.startsWith('blob:')) return () => URL.revokeObjectURL(judgedUrl);
  }, [judgedUrl]);
  return (
    <section className="screen anomaly-review">
      <PatchSummary project={project} facts={facts} />
      <div className="s4-grid">
        <div className="stack">
          <PatchTable facts={facts} />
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
              <JudgeError projectId={project.id} judge={judge} />
              {!judge.isPending && judge.data?.patch && (
                <div className="stack">
                  <div className="row">
                    <VerdictBadge
                      tone={judge.data.tone}
                      trial={judge.data.trial ?? !project.activeModelId}
                    >
                      {judge.data.verdict}
                    </VerdictBadge>
                    {judge.data.seconds !== null && (
                      <span className="small muted">
                        {R.seconds(judge.data.seconds, judge.data.roundTrip)}
                      </span>
                    )}
                  </div>
                  <JudgmentNotice project={project} judged={judge.data} />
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
      <ApplyBar
        held
        evaluationFacts={facts.evaluationFacts}
        projectId={project.id}
        task={project.task}
        missed={facts.evaluationFacts?.missed}
        unit="장"
      />
    </section>
  );
}

export function PatchSummary({
  project,
  facts,
  embedded = false,
}: {
  project: Pick<Project, 'name' | 'task'>;
  facts: PatchResults;
  embedded?: boolean;
}) {
  const defects = facts.photos.filter((p) => p.defective);
  const good = facts.photos.filter((p) => !p.defective);
  const count = (list: PatchResultPhoto[], v: PatchResultPhoto['verdict']) =>
    list.filter((p) => p.verdict === v).length;
  const allGoodRejected =
    good.length > 0 &&
    facts.photos.length === facts.total &&
    facts.falseRejects === good.length &&
    good.every((p) => p.verdict === 'NG');
  const task = project.task;
  return (
    <div className="verdict-hero">
      <div>
        {embedded ? (
          <h3>{M.title}</h3>
        ) : (
          <>
            <p className="eyebrow">{M.eyebrow(TASKS[task].title, project.name)}</p>
            <PageHeading>{M.title}</PageHeading>
          </>
        )}
        <WarningBox tone="warn" title={M.purpose} body={M.note} />
        <ul className="facts">
          {defects.length === 0 ? (
            <li>{M.noDefects}</li>
          ) : (
            <li className={count(defects, 'OK') > 0 ? 'bad' : undefined}>
              {M.defectLine(defects.length, count(defects, 'NG'), count(defects, 'REVIEW'))}
            </li>
          )}
          {facts.missed > 0 && <li className="bad">{M.passedDefect(facts.missed)}</li>}
          {good.length === 0 ? (
            <li>{M.noGood}</li>
          ) : (
            <li>{M.goodLine(good.length, count(good, 'NG'), count(good, 'REVIEW'))}</li>
          )}
        </ul>
        <p className="small">
          {facts.usedForSelection ? M.basisVal(facts.total) : M.basisTest(facts.total)}
        </p>
        <p className="small">{M.thresholdLine(patchThreshold(facts.threshold))}</p>

        {facts.stale && <WarningBox tone="info" title={R.justDone} body={M.staleNote} />}
      </div>
      <div className="score">
        <span className="num">{M.reviewCount(facts.review)}</span>
        <span className="cap">{M.reviewScope(facts.total, facts.split)}</span>
        {allGoodRejected && (
          <WarningBox
            tone="warn"
            title={M.allGoodRejected(good.length, facts.split)}
            body={M.rejectedSeparate}
          />
        )}
        <p className="small">{M.noPassNote}</p>
        {defects.length > 0 &&
          (!facts.evaluationFacts ? (
            <p className="small">{M.unverified}</p>
          ) : facts.evaluationFacts.missed > 0 ? (
            <p className="small bad">{M.beforeHold(facts.evaluationFacts.missed)}</p>
          ) : null)}
      </div>
    </div>
  );
}
export function PatchTable({
  facts,
  embedded = false,
}: {
  facts: PatchResults;
  embedded?: boolean;
}) {
  const Heading = embedded ? 'h3' : 'h2';
  const [shown, setShown] = useState(PAGE);
  const sorted = useMemo(
    () => [...facts.photos].sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name)),
    [facts.photos],
  );
  const hasThumbs = sorted.some((p) => p.thumbnailUrl);
  const [opened, setOpened] = useState<number | null>(null);
  const gallery = useMemo(
    () => sorted.flatMap((row) => (row.evidence ? [{ ...row, evidence: row.evidence }] : [])),
    [sorted],
  );
  const positions = useMemo(
    () => new Map(gallery.map((row, i) => [row.evidence.id, i])),
    [gallery],
  );
  return (
    <div>
      <Heading>
        {M.photosTitle} <span className="count">{facts.photos.length}</span>
      </Heading>
      <p className="muted section-lead">{sorted.length === 0 ? M.noPhotos : M.photosLead}</p>
      {gallery.length > 0 && (
        <p className="small">
          {M.evidenceOpen}
          {gallery.length < sorted.length && ' ' + M.evidencePartial}
        </p>
      )}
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
                      <PatchThumbnail
                        row={p}
                        open={() => setOpened(positions.get(p.evidence?.id ?? '') ?? null)}
                      />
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
                    <VerdictBadge tone={tone[p.verdict]}>{verdictWord[p.verdict]}</VerdictBadge>
                  </td>
                  <td className="num mono">
                    {p.score === null ? M.scoreNone : patchScore(p.score, facts.threshold)}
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
      <p className="small muted">{M.scoreHint}</p>
      {gallery.length === 0 && sorted.length > 0 && <p className="small muted">{M.evidenceHere}</p>}
      {opened !== null && (
        <PatchPhotos
          items={gallery}
          initial={opened}
          onClose={() => setOpened(null)}
          threshold={facts.threshold}
        />
      )}
    </div>
  );
}
