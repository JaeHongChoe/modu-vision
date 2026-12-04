import { useEffect, useMemo, useState } from 'react';
import {
  ApiError,
  usePreviewEnhancement,
  useSetEnhancementRecipe,
  type EnhancementMethod,
  type EnhancementPhoto,
  type EnhancementPreview,
  type RestorationModel,
} from '../../api';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { Card } from '../../components/Card';
import { Fold } from '../../components/Fold';
import { Pill } from '../../components/Tag';
import {
  changesSize,
  draftFor,
  isLearned,
  recipeBody,
  recipeProblem,
  type RecipeDraft,
} from '../../domain/enhancement';
import { enhancement as M } from '../../messages.enhancement';
import type { CatalogueModel } from '../../api/training';
import { CompareView } from './CompareView';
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
      : { usable: false, reason: M.restorationModelNone };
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
  /** 분류·검출·분할이면 검사 전처리를 설정할 수 있다. 검출·분할은 크기를 바꾸는 방법을 못 쓴다. */
  recipeTask,
  recipeBusy,
}: {
  projectId: string;
  catalogue: CatalogueModel[];
  photos: EnhancementPhoto[];
  restorationModels: RestorationModel[];
  recipeTask: 'none' | 'classification' | 'geometry';
  recipeBusy: boolean;
}) {
  const [method, setMethod] = useState<EnhancementMethod>('denoise');
  const entry = catalogue.find((m) => m.model === method);
  const [draft, setDraft] = useState<RecipeDraft>(() => draftFor('denoise', undefined));
  const [photoId, setPhotoId] = useState('');
  const [shown, setShown] = useState<{ preview: EnhancementPreview; photo: string } | null>(null);
  const preview = usePreviewEnhancement(projectId);
  const setRecipe = useSetEnhancementRecipe(projectId);
  const [saved, setSaved] = useState(false);

  // 서버 카탈로그가 도착하면 그 방법의 기본값으로 한 번 채운다.
  const [seeded, setSeeded] = useState<EnhancementMethod | null>(null);
  useEffect(() => {
    if (!entry || seeded === method) return;
    setSeeded(method);
    setDraft(draftFor(method, entry));
  }, [entry, method, seeded]);
  useEffect(() => {
    if (!photoId && photos[0]) setPhotoId(photos[0].id);
  }, [photos, photoId]);
  useEffect(() => {
    if (method === 'restoration' && !draft.modelId && restorationModels[0])
      setDraft((d) => ({ ...d, modelId: restorationModels[0]?.id ?? '' }));
  }, [method, draft.modelId, restorationModels]);

  const pick = (m: EnhancementMethod) => {
    setMethod(m);
    setDraft(
      draftFor(
        m,
        catalogue.find((c) => c.model === m),
      ),
    );
    setShown(null);
    setSaved(false);
    preview.reset();
    setRecipe.reset();
  };
  const problem = recipeProblem(draft, entry, M.params);
  const body = useMemo(() => recipeBody(draft, M.methods[method]), [draft, method]);
  const isOther = (m: CatalogueModel) => OTHER_METHODS.includes(m.model as EnhancementMethod);
  const main = catalogue.filter((m) => !isOther(m));
  const other = catalogue.filter(isOther);
  const blockedBySize = recipeTask === 'geometry' && changesSize(method);
  const photo = photos.find((p) => p.id === photoId);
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

      {isLearned(method) && <p className="small">{M.learnedNote}</p>}

      <RecipeFields
        idPrefix="enh"
        method={method}
        entry={entry}
        draft={draft}
        setDraft={setDraft}
        restorationModels={restorationModels}
      />
      {problem && (
        <p className="small" role="status">
          {problem}
        </p>
      )}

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
          disabled={!photoId || Boolean(problem) || preview.isPending}
          onClick={() =>
            preview.mutate(
              { photoId, recipe: body },
              { onSuccess: (p) => setShown({ preview: p, photo: photo?.name ?? '' }) },
            )
          }
        >
          {preview.isPending ? M.previewing : M.previewButton}
        </Button>
      </div>
      {preview.isError && (
        <FormError>
          {preview.error instanceof ApiError ? preview.error.message : M.previewFailed}
        </FormError>
      )}
      {shown && (
        <CompareView
          originalUrl={shown.preview.originalUrl}
          enhancedUrl={shown.preview.enhancedUrl}
          name={shown.photo}
          serverLabel={shown.preview.label}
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
              disabled={Boolean(problem) || blockedBySize || recipeBusy || setRecipe.isPending}
              onClick={() =>
                setRecipe.mutate(body, {
                  onSuccess: () => setSaved(true),
                  onError: () => setSaved(false),
                })
              }
            >
              {setRecipe.isPending ? M.recipeSetting : M.recipeSet}
            </Button>
          </div>
          {saved && <p role="status">{M.recipeSaved}</p>}
          {setRecipe.isError && (
            <FormError>
              {setRecipe.error instanceof ApiError ? setRecipe.error.message : M.recipeFailed}
            </FormError>
          )}
        </div>
      )}
    </Card>
  );
}
