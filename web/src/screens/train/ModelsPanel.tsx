import { weak as W } from '../../messages.weak';
import { ModelDelete } from './ModelDelete';
import { useState } from 'react';
import type { UseQueryResult } from '@tanstack/react-query';
import {
  ApiError,
  useCompareModels,
  useDescribeModel,
  useSetActiveModel,
  type CatalogueModel,
  type ModelList,
  type ModelListItem,
  type Project,
} from '../../api';
import { Button } from '../../components/Button';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { Pill } from '../../components/Tag';
import { SynthesisRecordView } from '../result/SynthesisRecord';
import { useToast } from '../../components/Toast';
import { modelName } from '../../domain/modelNames';
import {
  comparable,
  isFastClassifier,
  isKnownSetting,
  metricLine,
  secondsText,
  settingLabel,
  settingValue,
} from '../../domain/training';
import { formatUnix } from '../../domain/format';
import { training as M } from '../../messages';
import { ComparisonView } from './ComparisonView';
import { ModelRecord, isLegacyModel, stageText } from '../result/ModelRecord';
import { record as R } from '../../messages.record';

const letter = (i: number) => String.fromCharCode(65 + (i % 26));

/** 완료한 모델: 만든 때, 분할 기호, 기록된 설정, 사용할 모델 지정, 비교 */
export function ModelsPanel({
  project,
  models,
  catalogue,
}: {
  project: Project;
  models: UseQueryResult<ModelList>;
  catalogue: CatalogueModel[] | undefined;
}) {
  const toast = useToast();
  const setActive = useSetActiveModel(project.id);
  const compare = useCompareModels(project.id);
  const [picked, setPicked] = useState<string[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [hideCandidates, setHideCandidates] = useState(false);
  const all = models.data?.items ?? [];
  const candidateCount = all.filter((i) => i.searchId !== null).length;
  const items = hideCandidates ? all.filter((i) => i.searchId === null) : all;
  const active = models.data?.activeModelId ?? null;
  // 같은 분할 기록(digest)에 기호를 붙인다
  const groups = [...new Set(all.map((i) => i.splitDigest).filter((d): d is string => d !== null))];
  const canCompare = comparable(items, picked);
  const mixed = picked.length >= 2 && !canCompare && picked.length <= 5;
  // 가장 최근 학습은 후보 시험이 만든 모델이 아니라 사용자가 직접 학습한 모델이다.
  const latestId = all.find((i) => i.searchId === null)?.id ?? null;

  return (
    <section aria-labelledby="adv-models" className="stack">
      <h2 id="adv-models">{M.sectionModels}</h2>
      <p className="small muted">{M.modelsLead}</p>
      {models.isLoading && <LoadingBlock text={M.modelsLoading} />}
      {models.isError && (
        <ErrorBlock
          message={models.error instanceof ApiError ? models.error.message : M.modelsFailed}
          onRetry={() => void models.refetch()}
        />
      )}
      {models.data && all.length === 0 && <p className="muted">{M.modelsEmpty}</p>}
      {candidateCount > 0 && (
        <label className="check small">
          <input
            type="checkbox"
            checked={hideCandidates}
            onChange={(e) => setHideCandidates(e.target.checked)}
          />
          {M.hideCandidates}
        </label>
      )}
      {hideCandidates && candidateCount > 0 && (
        <p className="small muted" role="status">
          {M.candidatesHidden(candidateCount)}
        </p>
      )}
      {items.length > 0 && (
        <div className="table-scroll">
          <table className="data-table model-table">
            <caption className="sr">{M.modelsCaption}</caption>
            <thead>
              <tr>
                <th scope="col">{M.colPick}</th>
                <th scope="col">{M.colModel}</th>
                <th scope="col">{M.colMade}</th>
                <th scope="col">{M.colSplit}</th>
                <th scope="col">{M.colMetrics}</th>
                <th scope="col">{M.colState}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((m) => (
                <ModelRow
                  key={m.id}
                  projectId={project.id}
                  item={m}
                  group={m.splitDigest ? letter(groups.indexOf(m.splitDigest)) : null}
                  catalogue={catalogue}
                  inUse={m.id === active}
                  latest={m.id === latestId}
                  checked={picked.includes(m.id)}
                  expanded={open === m.id}
                  disabledPick={!picked.includes(m.id) && picked.length >= 5}
                  busy={setActive.isPending}
                  onPick={(on) =>
                    setPicked((p) => (on ? [...p, m.id] : p.filter((x) => x !== m.id)))
                  }
                  onToggle={() => setOpen(open === m.id ? null : m.id)}
                  onActive={() =>
                    setActive.mutate(m.id, {
                      onSuccess: () => toast(M.activeSet),
                      onError: (e) => toast(e instanceof ApiError ? e.message : M.activeFailed),
                    })
                  }
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {all.length > 0 && <p className="small muted">{M.metricNote}</p>}
      {items.length > 1 && (
        <div className="row">
          <Button
            disabled={!canCompare || compare.isPending}
            aria-busy={compare.isPending}
            onClick={() => compare.mutate(picked)}
          >
            {compare.isPending ? M.comparing : M.compare}
          </Button>
          <span className="small muted">
            {mixed ? M.compareDifferent : picked.length < 2 ? M.comparePick : ''}
          </span>
        </div>
      )}
      {compare.isPending && (
        <p role="status" className="small muted">
          {compare.stage === 'waiting'
            ? R.compare.waiting
            : compare.stage === 'evaluating'
              ? R.compare.evaluating
              : stageText(null, M.compareSlow)}
        </p>
      )}
      {compare.isError && (
        <p role="alert" className="form-error">
          {compare.error instanceof ApiError ? compare.error.message : M.compareFailed}
        </p>
      )}
      {compare.data && (
        <ComparisonView
          project={project}
          comparison={compare.data}
          items={items}
          catalogue={catalogue}
          activeModelId={active}
          onClose={() => compare.reset()}
        />
      )}
    </section>
  );
}

function ModelRow({
  projectId,
  item,
  catalogue,
  group,
  inUse,
  latest,
  checked,
  expanded,
  disabledPick,
  busy,
  onPick,
  onToggle,
  onActive,
}: {
  projectId: string;
  item: ModelListItem;
  catalogue: CatalogueModel[] | undefined;
  group: string | null;
  inUse: boolean;
  latest: boolean;
  checked: boolean;
  expanded: boolean;
  disabledPick: boolean;
  busy: boolean;
  onPick: (on: boolean) => void;
  onToggle: () => void;
  onActive: () => void;
}) {
  const n = modelName(item.model, catalogue);
  const name = item.name ?? n.primary;
  const val = metricLine('val', item.metrics.val);
  const test = metricLine('test', item.metrics.test);
  return (
    <>
      <tr className={inUse ? 'in-use' : undefined}>
        <td>
          <input
            type="checkbox"
            aria-label={M.modelAria(name)}
            checked={checked}
            disabled={disabledPick}
            onChange={(e) => onPick(e.target.checked)}
          />
        </td>
        <th scope="row">
          {name}
          {item.name && <span className="small muted"> · {n.primary}</span>}
          {n.secondary && <span className="small muted mono"> {n.secondary}</span>}
          {item.searchId !== null && (
            <>
              {' '}
              <Pill tone="warn" title={M.candidateTagNote}>
                {M.candidateTag}
              </Pill>
            </>
          )}
          {item.manifestDigest !== undefined && isLegacyModel(item) && (
            <>
              {' '}
              <Pill title={R.legacyTagNote}>{R.legacyTag}</Pill>
            </>
          )}
          {item.note && <span className="small muted note-line">{item.note}</span>}
          {item.speed && (
            <span className="small muted"> · {M.speedWord[item.speed] ?? item.speed}</span>
          )}
          {typeof item.trainingOptions?.trainingSeconds === 'number' && (
            <span className="small muted">
              {' '}
              · {M.trainedIn(secondsText(item.trainingOptions.trainingSeconds))}
            </span>
          )}
          {item.warmStart && <span className="small muted"> · {M.canContinue}</span>}
        </th>
        <td className="small">{formatUnix(item.createdAt)}</td>
        <td>
          {group ? (
            <Pill>{M.splitGroup(group)}</Pill>
          ) : (
            <span className="small muted">{M.splitUnknown}</span>
          )}
        </td>
        <td className="small">
          {val || test ? (
            <>
              {val && <span className="metric-line">{val}</span>}
              {test && <span className="metric-line">{test}</span>}
            </>
          ) : (
            <span className="muted">{M.metricNone}</span>
          )}
        </td>
        <td>
          <div className="row">
            {inUse && <Pill tone="ok">{M.inUse}</Pill>}
            {latest && <Pill>{M.latest}</Pill>}
            {!inUse && (
              <Button size="sm" disabled={busy} onClick={onActive}>
                {busy ? M.settingActive : M.setActive}
              </Button>
            )}
            <Button size="sm" variant="ghost" aria-expanded={expanded} onClick={onToggle}>
              {expanded ? M.hideSettings : M.showSettings}
            </Button>
          </div>
        </td>
      </tr>
      {expanded && (
        <tr>
          <td colSpan={6}>
            <Recorded projectId={projectId} item={item} inUse={inUse} />
          </td>
        </tr>
      )}
    </>
  );
}

function Recorded({
  projectId,
  item,
  inUse,
}: {
  projectId: string;
  item: ModelListItem;
  inUse: boolean;
}) {
  const toast = useToast();
  const describe = useDescribeModel(projectId);
  const [name, setName] = useState(item.name ?? '');
  const [note, setNote] = useState(item.note ?? '');
  const entries = Object.entries(item.trainingOptions ?? {}).filter(([k]) => isKnownSetting(k));
  const dirty = name !== (item.name ?? '') || note !== (item.note ?? '');
  return (
    <div className="stack recorded">
      <h3>{M.recordedTitle}</h3>
      {item.pretrainedWeights && (
        <p>
          {
            W.pretrainedFact[
              item.pretrainedWeights.used ? 'used' : (item.pretrainedWeights.reason ?? 'off')
            ]
          }
        </p>
      )}
      {!item.pretrainedWeights && typeof item.trainingOptions?.initialization === 'string' && (
        <p>
          초기화 ·{' '}
          {item.trainingOptions.initialization === 'pretrained'
            ? '사전학습'
            : item.trainingOptions.initialization === 'warm_start'
              ? '이전 모델'
              : '처음부터 학습'}
          {typeof item.trainingOptions.weightsSha256 === 'string' && (
            <>
              {' '}
              · SHA-256 <code>{item.trainingOptions.weightsSha256}</code>
            </>
          )}
        </p>
      )}
      {isFastClassifier(item.model) && <p className="small">{M.engineFast}</p>}
      {entries.length === 0 ? (
        <p className="small muted">{M.settingsUnknown}</p>
      ) : (
        <dl className="facts-list">
          {entries.map(([k, v]) => (
            <div key={k} className="contents">
              <dt>{settingLabel(k)}</dt>
              <dd>{settingValue(k, v)}</dd>
            </div>
          ))}
        </dl>
      )}
      {item.trainingOptions?.synthesis != null && (
        <SynthesisRecordView projectId={projectId} modelId={item.id} />
      )}
      <p className="small muted">
        {item.splitCounts
          ? M.splitCounts(item.splitCounts.train, item.splitCounts.val, item.splitCounts.test)
          : M.splitCountsUnknown}
      </p>
      <ModelRecord projectId={projectId} model={item} compact />
      <h3>{M.renameTitle}</h3>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          describe.mutate(
            { modelId: item.id, name: name.trim() || null, note: note.trim() || null },
            {
              onSuccess: () => toast(M.renameSaved),
              onError: (err) => toast(err instanceof ApiError ? err.message : M.renameFailed),
            },
          );
        }}
      >
        <div className="field">
          <label htmlFor={`name-${item.id}`}>{M.renameName}</label>
          <input
            id={`name-${item.id}`}
            className="input"
            maxLength={120}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`note-${item.id}`}>{M.renameNote}</label>
          <textarea
            id={`note-${item.id}`}
            className="input"
            rows={2}
            maxLength={2000}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          <span className="hint">{M.renameHelp}</span>
        </div>
        <div>
          <Button type="submit" size="sm" disabled={!dirty || describe.isPending}>
            {describe.isPending ? M.renameSaving : M.renameSave}
          </Button>
        </div>
      </form>
      <ModelDelete
        projectId={projectId}
        modelId={item.id}
        name={item.name ?? modelName(item.model).primary}
        inUse={inUse}
      />
    </div>
  );
}
