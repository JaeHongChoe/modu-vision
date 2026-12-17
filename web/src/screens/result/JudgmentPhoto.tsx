import { useState, type CSSProperties, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useCapabilities } from '../../api/context';
import type { JudgeResult, Mark, Photo, Project } from '../../api/types';
import { operatePath } from '../operation/paths';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { PhotoView } from '../../components/PhotoView';
import { VerdictBadge } from '../../components/VerdictBadge';
import { common, detection as D, lightbox as LB, result as M } from '../../messages';

/** 결과 확인에서 한 장씩 시험한 판정은 운영 모델로 판정해도 검사 기록에 쌓이지 않는다. */
export function JudgmentNotice({
  judged,
  project,
  blocked = false,
}: {
  judged: Pick<JudgeResult, 'tone' | 'trial'>;
  project: Pick<Project, 'id' | 'access' | 'activeModelId' | 'blockedModelIds'>;
  blocked?: boolean;
}) {
  const { inspection } = useCapabilities();
  const canStart =
    inspection &&
    !blocked &&
    !judged.trial &&
    project.activeModelId &&
    !project.blockedModelIds?.includes(project.activeModelId) &&
    (!project.access || project.access.actions.includes('operate'));
  return (
    <p className="judged-scope small">
      {judged.tone === 'recheck' ? M.noReview : M.noRecord}
      {canStart && (
        <>
          {' '}
          <Link className="link" to={operatePath(project.id, 'inspect')}>
            {M.recordInFolder}
          </Link>
        </>
      )}
    </p>
  );
}

/** 단일 판정의 사진과 표시를 그대로 확대한다. 선택한 후보와 시험 여부도 함께 확인한다. */
export function JudgmentPhoto({
  judged,
  trial,
  marks = judged.marks,
  fullImage = false,
  image,
  controls,
  selection,
}: {
  judged: JudgeResult;
  trial: boolean;
  marks?: Mark[];
  fullImage?: boolean;
  image?: ReactNode;
  controls?: ReactNode;
  selection?: string;
}) {
  const { photo } = judged;
  const original = fullImage && photo.original;
  const fit =
    original && original.height > 0 && original.width > 0
      ? ({ '--preview-ratio': original.width / original.height } as CSSProperties)
      : undefined;
  const [zoom, setZoom] = useState<number | null>(null);
  const [local, setLocal] = useState<Photo['original']>();
  const [failed, setFailed] = useState(false);
  const [show, setShow] = useState(true);
  return (
    <>
      <button
        type="button"
        className={fit ? 'ph ph-zoom fit-detection' : 'ph ph-zoom'}
        style={fit}
        aria-label={LB.zoom(photo.file)}
        data-photo={photo.id}
        onClick={() => setZoom(0)}
        onLoadCapture={({ target }) => {
          // 서버가 준 미리 보기 크기를 원본 크기로 쓰지 않는다.
          if (
            !photo.original &&
            photo.url.startsWith('blob:') &&
            target instanceof HTMLImageElement &&
            target.src === photo.url
          )
            setLocal({ url: photo.url, width: target.naturalWidth, height: target.naturalHeight });
        }}
      >
        {image ??
          (failed ? (
            <span className="ph-missing small">{common.loadFailedTitle}</span>
          ) : marks.length || fullImage ? (
            <PhotoView photo={photo} marks={marks} label={M.judgedPhoto} fullImage={fullImage} />
          ) : (
            <img src={photo.url} alt={M.judgedPhoto} onError={() => setFailed(true)} />
          ))}
      </button>
      {zoom !== null && (
        <PhotoLightbox
          photos={[local ? { ...photo, original: local } : photo]}
          index={zoom}
          onIndex={setZoom}
          onClose={() => {
            setZoom(null);
            setShow(true);
          }}
          caption={() => (
            <div className="row">
              <VerdictBadge tone={judged.tone} trial={trial}>
                {judged.verdict}
              </VerdictBadge>
              <span className="small muted">{M.singleOnly}</span>
            </div>
          )}
          marksOf={() => (show ? marks : [])}
          image={image ? () => image : undefined}
          controls={() => (
            <>
              {controls}
              {marks.length > 0 && (
                <label className="check small">
                  <input
                    type="checkbox"
                    checked={show}
                    onChange={(e) => setShow(e.target.checked)}
                  />
                  {D.showCandidates}
                </label>
              )}
              {selection && show && <span className="judged-selection small">{selection}</span>}
            </>
          )}
        />
      )}
    </>
  );
}
