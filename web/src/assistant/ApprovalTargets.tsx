import { newPhotoAsk, photoToCheck } from '../api/photoAsk';
import { cardPhotoUrl, type CardPhoto } from './cardPhotos';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useDataset } from '../api';
import { Button } from '../components/Button';
import { modelNumber } from '../domain/modelNames';
import { readerResultPath } from '../domain/reading';
import { reading } from '../messages.reading';
import { assistantLocal as L } from '../messages.assistantLocal';
import { approvalTargets as T } from '../messages.review';
import type { ProposalOutline } from './approvalPreview';
import type { ApprovalItem } from './timeline';

type TargetPhoto = { id: string; name: string };

function Thumbnail({ url, outline }: { url: string; outline?: ProposalOutline }) {
  const [failed, setFailed] = useState(false);
  if (failed)
    return (
      <span className="small muted" role="img" aria-label={T.missingImage}>
        {T.missingImage}
      </span>
    );
  const photo = (
    <img src={url} alt="" loading="lazy" draggable={false} onError={() => setFailed(true)} />
  );
  if (!outline) return photo;
  const { width, height, points } = outline;
  return (
    <span className="ap-proposal-mark" style={{ aspectRatio: `${width}/${height}` }}>
      {photo}
      <svg viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
        <polygon points={points.join(' ')} />
        <polygon points={points.join(' ')} />
      </svg>
    </span>
  );
}

type TargetProps = {
  projectId: string;
  photos: TargetPhoto[];
  pending: boolean;
  outline?: ProposalOutline;
  transcript?: NonNullable<ApprovalItem['pendingTranscript']>;
};

export function ApprovalTargets(props: TargetProps) {
  if (props.transcript) return <Targets {...props} />;
  return <DatasetTargets {...props} />;
}

function DatasetTargets(props: TargetProps) {
  const { data } = useDataset(props.projectId);
  return <Targets {...props} data={data} />;
}

/** 제외한 사진은 등록된 사진 목록에 없고, 되돌리기 전까지 별도 주소에서만 볼 수 있다. */
export function ExcludedTargets(props: TargetProps) {
  return <Targets {...props} excluded />;
}

/** 승인 때의 파일 이름을 보존한다. 첫 쪽에 없는 사진도 서버가 확인한 번호로 미리 볼 수 있다. */
function Targets({
  projectId,
  photos,
  pending,
  transcript,
  outline,
  data,
  excluded,
}: TargetProps & { data?: ReturnType<typeof useDataset>['data']; excluded?: boolean }) {
  const navigate = useNavigate();
  const loaded =
    data?.kind === 'classification'
      ? data.photos
      : Object.fromEntries((data?.photos ?? []).map((photo) => [photo.id, photo]));
  const selectable =
    data?.kind === 'classification'
      ? photos
          .map((p) => p.id)
          .filter((id) => Object.hasOwn(loaded, id))
          .slice(0, 200)
      : [];
  const query = selectable.length ? `?show=${encodeURIComponent(selectable.join(','))}` : '';
  const list = (group: TargetPhoto[]) => (
    <ul
      className={
        transcript
          ? 'ap-target-list ap-transcript-photo'
          : outline
            ? 'ap-target-list ap-proposal-photo'
            : 'ap-target-list'
      }
    >
      {group.map(({ id, name }) => {
        const local = Object.hasOwn(loaded, id) ? loaded[id] : undefined;
        const url =
          local?.url ??
          `/api/v2/projects/${encodeURIComponent(projectId)}/photos/${excluded ? 'excluded/' : ''}${encodeURIComponent(id)}/thumbnail`;
        return (
          <li key={id}>
            {pending && <Thumbnail key={url} url={url} outline={outline} />}
            <bdi className="mono small">
              {transcript
                ? reading.train.readers.id(modelNumber(transcript.modelId))
                : name || local?.file || id}
            </bdi>
          </li>
        );
      })}
    </ul>
  );
  return (
    <div className="ap-targets" data-approval-targets>
      {list(photos.slice(0, T.max))}
      {photos.length > T.max && (
        <details>
          <summary>{T.more(photos.length, photos.length - T.max)}</summary>
          {list(photos.slice(T.max))}
        </details>
      )}
      {pending && excluded && (
        <Button
          size="sm"
          onClick={() => navigate(`/p/${projectId}/data`, { state: { openExcluded: true } })}
        >
          {T.excluded}
        </Button>
      )}
      {pending && transcript && (
        <div className="tl-write-values">
          <b>{L.transcript.title(transcript.revision)}</b>
          {transcript.accepted && <p>{L.transcript.replaces}</p>}
          <dl>
            {transcript.texts.map((text, i) => (
              <div key={i}>
                <dt>{L.transcript.region(i + 1)}</dt>
                <dd>
                  <bdi className="mono">{JSON.stringify(text)}</bdi>
                </dd>
                {transcript.accepted && (
                  <dd className="small muted">
                    {L.transcript.previous}{' '}
                    <bdi className="mono">{JSON.stringify(transcript.accepted[i])}</bdi>
                  </dd>
                )}
              </div>
            ))}
          </dl>
          <Button
            size="sm"
            onClick={() =>
              navigate(readerResultPath(projectId, transcript.modelId, transcript.photoId))
            }
          >
            {L.transcript.open}
          </Button>
        </div>
      )}
      {pending && !excluded && !transcript && (
        <Button size="sm" onClick={() => navigate(`/p/${projectId}/data${query}`)}>
          {selectable.length === photos.length
            ? T.show
            : selectable.length
              ? T.partial(selectable.length)
              : T.open}
        </Button>
      )}
    </div>
  );
}

/** 화면에 올린 쪽의 사진만 요청한다. 이전 사용자의 사본을 쓰지 않는다. */
export function SelectionPhotos({
  project,
  tool,
  photos,
}: {
  project: string;
  tool: string;
  photos: CardPhoto[];
}) {
  const [start, page] = useState(0);
  const [ask] = useState(newPhotoAsk);
  const end = Math.min(start + T.max, photos.length);
  return (
    <div className="ap-targets" data-approval-targets>
      <div className="tl-acts">
        {photos.length > T.max && (
          <Button size="sm" disabled={!start} onClick={() => page(start - T.max)}>
            {L.writeChange.previous}
          </Button>
        )}
        <span role="status">
          전체 {photos.length.toLocaleString('ko-KR')}장
          {photos.length > T.max && ' · ' + (start + 1) + '–' + end}
        </span>
        {photos.length > T.max && (
          <Button size="sm" disabled={end === photos.length} onClick={() => page(end)}>
            {L.writeChange.next}
          </Button>
        )}
      </div>
      <ul className="ap-target-list">
        {photos.slice(start, end).map(({ id, name, label }) => (
          <li key={id}>
            <Thumbnail url={photoToCheck(cardPhotoUrl(project, tool, id), ask)} />
            <bdi className="small mono">{name}</bdi>
            <bdi className="small mono">{label}</bdi>
          </li>
        ))}
      </ul>
    </div>
  );
}
