import { Link } from 'react-router-dom';
import type { WaitingTruth } from '../../api/generated';
import { field } from '../../messages.field';
import type { ReviewEntryState } from '../inspection/useReviewEntry';
import { operatePath } from '../operation/paths';

const M = field.compare.waiting;
const SHOWN = 20;

/** 판정이 확정되지 않아 비교를 막고 있는 고정 평가 사진. 사진마다 이유와 확정하는 곳을 함께 적는다. */
export function WaitingTruths({ id, photos }: { id: string; photos: WaitingTruth[] }) {
  return (
    <div className="warn" role="group" aria-label={M.title(photos.length)}>
      <b>{M.title(photos.length)}</b>
      <p>{M.body}</p>
      <ul>
        {photos.slice(0, SHOWN).map((photo) => {
          const name = photo.name || M.noName;
          const state: ReviewEntryState = { review: true, photoId: photo.photoId ?? undefined };
          return (
            <li key={photo.decisionId}>
              <b>{name}</b>
              {' · '}
              {photo.run ? (photo.inspection ?? M.number(photo.decisionId)) : M.line}{' '}
              {photo.openable &&
                (photo.run ? (
                  <Link
                    className="link"
                    to={operatePath(id, `inspect/${encodeURIComponent(photo.run)}`)}
                    state={state}
                  >
                    {M.open(name)}
                  </Link>
                ) : (
                  <Link
                    className="link"
                    to={operatePath(id, `inspect/line/${encodeURIComponent(photo.decisionId)}`)}
                  >
                    {M.open(name)}
                  </Link>
                ))}
              <p className="small">
                {photo.message}
                {!photo.openable && ` ${M.number(photo.decisionId)}`}
              </p>
            </li>
          );
        })}
      </ul>
      {photos.length > SHOWN && <p className="small">{M.more(photos.length - SHOWN)}</p>}
    </div>
  );
}
