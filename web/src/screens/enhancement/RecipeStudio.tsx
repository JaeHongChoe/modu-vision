import { permission } from '../../messages.access';
import { useMemo, useState } from 'react';
import {
  ApiError,
  usePreviewEnhancement,
  useRestorationResults,
  type useSetEnhancementRecipe,
  type ResolvedRecipe,
  type EnhancementMethod,
  type EnhancementPhoto,
  type RestorationModel,
} from '../../api';
import { ErrorBlock } from '../../components/StateMessage';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { Pill } from '../../components/Tag';
import {
  bodyFromResolved,
  changesSize,
  draftFor,
  matchesRecipe,
  isLearned,
  recipeBody,
  recipeProblem,
  type RecipeDraft,
} from '../../domain/enhancement';
import { enhancement as M } from '../../messages.enhancement';
import type { CatalogueModel } from '../../api/training';
import { CompareView } from './CompareView';
import { useComparePreferences } from './useComparePreferences';
import { RecipeFields } from './RecipeFields';

/** 기본 목록에서 접어 두는 방법: 사진을 확대하는 방법과 학습형 방법 */
const OTHER_METHODS: EnhancementMethod[] = ['restoration', 'bicubic', 'lanczos', 'realesrnet'];

function methodState(
  m: CatalogueModel,
  restorationModels: RestorationModel[],
): { usable: boolean; reason: string | null } {
  const method = m.model as EnhancementMethod;
  if (method === 'restoration')
    return restorationModels.length > 0
      ? { usable: true, reason: null }
      : { usable: false, reason: m.trainable ? M.restorationModelNone : M.restorationNotInstalled };
  return m.engineAvailable
    ? { usable: true, reason: null }
    : { usable: false, reason: M.notInstalled };
}

/**
 * 방법 목록(서버의 설치 상태와 매개변수 범위), 원본과 나란히 보는 미리보기,
 * 그리고 (검사 프로젝트에서) 그 방법을 검사 전처리로 설정하는 동작.
 */
export function RecipeStudio({
  projectId,
  catalogue,
  photos,
  restorationModels,
  restorationId,
  onModelChange,
  /** 분류·검출·분할이면 검사 전처리를 설정할 수 있다. 검출·분할은 크기를 바꾸는 방법을 못 쓴다. */
  recipeTask,
  recipeBusy,
  activeRecipe,
  manage,
  setRecipe,
}: {
  activeRecipe: ResolvedRecipe | null;
  manage: boolean;
  setRecipe: ReturnType<typeof useSetEnhancementRecipe>;
  projectId: string;
  catalogue: CatalogueModel[];
  photos: EnhancementPhoto[];
  restorationModels: RestorationModel[];
  restorationId: string | undefined;
  onModelChange: (id: string) => void;
  recipeTask: 'none' | 'classification' | 'geometry';
  recipeBusy: boolean;
}) {
  const initial = (method: EnhancementMethod) => {
    const next = draftFor(
      method,
      catalogue.find((m) => m.model === method),
    );
    if (method === 'restoration') next.modelId = restorationId ?? '';
    return next;
  };
  const [draft, setDraft] = useState<RecipeDraft>(() =>
    initial(recipeTask === 'none' && restorationId ? 'restoration' : 'denoise'),
  );
  const { method } = draft;
  const entry = catalogue.find((m) => m.model === method);
  const [pickedPhoto, setPhotoId] = useState('');
  const preview = usePreviewEnhancement(projectId);
  const preferences = useComparePreferences();
  const paired = method === 'restoration' && recipeTask === 'none';
  const results = useRestorationResults(projectId, paired ? draft.modelId : null);
  const example = paired ? results.data?.photos[0] : undefined;
  const preferred = example?.lowPhotoId ?? example?.highPhotoId;
  const missingInput = preferred && !photos.some((p) => p.id === preferred);
  const waitingInput = paired && !results.data;
  const photoId =
    pickedPhoto || (waitingInput || missingInput ? '' : (preferred ?? photos[0]?.id ?? ''));
  const pick = (m: EnhancementMethod) => {
    setDraft(initial(m));
    preview.reset();
  };
  const problem = recipeProblem(draft, entry, M.params);
  const body = useMemo(() => recipeBody(draft, M.methods[method]), [draft, method]);
  const isOther = (m: CatalogueModel) => OTHER_METHODS.includes(m.model as EnhancementMethod);
  const main = catalogue.filter((m) => !isOther(m));
  const other = catalogue.filter(isOther);
  const blockedBySize = recipeTask === 'geometry' && changesSize(method);
  const photo = photos.find((p) => p.id === photoId);
  // 이전 사진을 새 사진으로 오인하지 않도록 처리 도중에 바뀐 값까지 대조한다.
  const current = problem ? null : body;
  const previewMatches =
    photo?.id === preview.variables?.photoId && matchesRecipe(preview.variables?.recipe, current);
  const savedMatches = matchesRecipe(setRecipe.variables, current);
  const alreadyActive =
    activeRecipe !== null && matchesRecipe(bodyFromResolved(activeRecipe), current);
  const shown = previewMatches && photo ? preview.data : undefined;
  const card = (m: CatalogueModel) => {
    const k = m.model as EnhancementMethod;
    const st = methodState(m, restorationModels);
    const licence = `${M.licenceCode} ${m.codeLicence.name ?? '—'} · ${
      m.weightLicence.name ? `${M.licenceWeight} ${m.weightLicence.name}` : M.licenceNone
    }`;
    return (
      <label
        key={m.model}
        title={licence}
        className={['enh-method', method === k && 'on', !st.usable && 'off']
          .filter(Boolean)
          .join(' ')}
      >
        <input
          type="radio"
          name="enh-method"
          value={m.model}
          checked={method === k}
          disabled={!st.usable}
          onChange={() => pick(k)}
        />
        <span>
          <b>{M.methods[k] ?? m.displayName ?? m.model}</b>
          <span className="small muted">{M.methodUse[k] ?? m.typicalUse}</span>
          {(isLearned(k) || !st.usable) && (
            <span className="meta">
              {isLearned(k) && <Pill tone="warn">{M.learnedMark}</Pill>}
              {!st.usable && <Pill tone="bad">{st.reason ?? M.notInstalled}</Pill>}
            </span>
          )}
        </span>
      </label>
    );
  };
  return (
    <Card pad role="region" className="stack" aria-labelledby="enh-catalogue">
      <h2 id="enh-catalogue" className="h3">
        {M.catalogueTitle}
      </h2>
      <p className="small muted">{M.limits}</p>
      <fieldset className="stack enh-fieldset">
        <legend className="sr">{M.catalogueTitle}</legend>
        <div className="enh-methods">{main.map(card)}</div>
        <Fold summary={M.otherMethods} open={other.some((m) => m.model === method)}>
          <div className="enh-methods">{other.map(card)}</div>
        </Fold>
      </fieldset>

      {recipeTask !== 'none' && isLearned(method) && <p className="small">{M.learnedNote}</p>}

      <RecipeFields
        idPrefix="enh"
        method={method}
        entry={entry}
        draft={draft}
        setDraft={setDraft}
        restorationModels={restorationModels}
        onModelChange={onModelChange}
      />
      {problem && (
        <p className="small" role="status">
          {problem}
        </p>
      )}

      {paired && results.isError && (
        <ErrorBlock message={M.resultsFailed} onRetry={() => void results.refetch()} />
      )}
      {paired && results.data?.degradation && <p className="small muted">{M.previewSynthetic}</p>}
      {missingInput && !pickedPhoto && <p role="status">{M.inputFallback}</p>}
      <div className="enh-preview-row">
        <div className="field">
          <label htmlFor="enh-photo">{M.photoLabel}</label>
          {photos.length === 0 ? (
            <p role="status">{M.noPhotos}</p>
          ) : (
            <select
              id="enh-photo"
              className="select"
              value={photoId}
              onChange={(e) => setPhotoId(e.target.value)}
            >
              {(waitingInput || missingInput) && <option value="">{M.photoLabel}</option>}
              {photos.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          )}
        </div>
        <Button
          variant={recipeTask === 'none' ? 'primary' : 'default'}
          disabled={
            !photo || (paired && results.isLoading) || Boolean(problem) || preview.isPending
          }
          onClick={() => preview.mutate({ photoId, recipe: body })}
        >
          {preview.isPending ? M.previewing : M.previewButton}
        </Button>
      </div>
      {previewMatches && preview.isError && (
        <FormError>
          {preview.error instanceof ApiError ? preview.error.message : M.previewFailed}
        </FormError>
      )}
      {shown && (
        <CompareView
          preferences={preferences}
          originalUrl={shown.originalUrl}
          enhancedUrl={shown.enhancedUrl}
          name={photo?.name ?? ''}
          serverLabel={shown.label}
        />
      )}

      {recipeTask !== 'none' && (
        <div className="stack">
          {blockedBySize && <p className="small">{M.scaleNote}</p>}
          {isLearned(method) && <p className="small">{M.recipeLearnedOffReason}</p>}
          {recipeBusy && <p className="small">{M.recipeBusy}</p>}
          <p className="small muted">{M.recipeCheck}</p>
          <div className="row">
            <Button
              variant="primary"
              disabled={
                !manage ||
                Boolean(problem) ||
                blockedBySize ||
                recipeBusy ||
                setRecipe.changing ||
                alreadyActive
              }
              onClick={() => setRecipe.mutate(body)}
            >
              {setRecipe.isPending && setRecipe.variables !== null ? M.recipeSetting : M.recipeSet}
            </Button>
          </div>
          {alreadyActive && !(savedMatches && setRecipe.isError) && (
            <p role="status">
              {savedMatches && setRecipe.isSuccess ? M.recipeSaved : M.recipeInUse}
            </p>
          )}
          {!manage && <p className="small muted">{permission.manage}</p>}
          {savedMatches && setRecipe.isError && (
            <FormError>
              {setRecipe.error instanceof ApiError ? setRecipe.error.message : M.recipeFailed}
            </FormError>
          )}
        </div>
      )}
    </Card>
  );
}
