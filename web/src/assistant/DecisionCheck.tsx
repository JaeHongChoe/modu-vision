import { useState } from 'react';
import { newPhotoAsk, photoToCheck } from '../api/photoAsk';
import { Button } from '../components/Button';
import { Drawer } from '../components/Dialogs';
import { reviewFlow } from '../messages.review';
import { assistantLocal as L } from '../messages.assistantLocal';
import type { RegionMark, Verification } from './decisionApproval';

const D = L.decision;

function Outline({ mark }: { mark: RegionMark }) {
  return (
    <>
      <polygon
        points={mark.points}
        vectorEffect="non-scaling-stroke"
        strokeWidth="5"
        stroke="var(--stage)"
        fill="none"
      />
      <polygon
        points={mark.points}
        vectorEffect="non-scaling-stroke"
        strokeWidth="2"
        stroke="var(--mark-amber)"
        fill="none"
      />
    </>
  );
}

type Props = {
  verification: Verification;
  disabled: boolean;
  viewport: React.RefObject<HTMLDivElement>;
  onLoaded: (ready: boolean) => void;
  checked: boolean;
  onCheck: (value: boolean) => void;
};

/** 사진은 승인을 기다리는 동안에만 화면에서 직접 조회한다. */
export function DecisionCheck({
  verification,
  disabled,
  checked,
  onCheck,
  viewport,
  onLoaded,
}: Props) {
  const { photo, confirm, mark, title: called = D.preview } = verification;
  // 카드를 열 때와 다시 시도할 때마다 서버에서 새로 받는다. 브라우저의 사본은 사진을 본 기록이 되지 않는다.
  const [ask, setAsk] = useState(newPhotoAsk);
  const url = verification.url && photoToCheck(verification.url, ask);
  const [status, setStatus] = useState<'loading' | 'loaded' | 'failed'>('loading');
  const [open, setOpen] = useState(false);
  const [marked, setMarked] = useState(true);
  const [zoom, setZoom] = useState(false);
  const fail = () => {
    onLoaded(false);
    setStatus('failed');
    onCheck(false);
    setOpen(false);
  };
  const retry = () => {
    onCheck(false);
    setAsk(newPhotoAsk());
    setStatus('loading');
  };
  const title = mark ? photo + ' · ' + mark.title : photo;
  const view = mark ? '0 0 ' + mark.width + ' ' + mark.height : undefined;
  return (
    <div className="tl-decision">
      {verification.opinion && (
        <p>
          <b>{reviewFlow.opinionTitle}</b> · {verification.opinion}
        </p>
      )}
      {url &&
        (status === 'failed' ? (
          <>
            <p className="tl-note" role="alert">
              {D.unavailable}
            </p>
            <Button size="sm" onClick={retry} disabled={disabled}>
              {D.retry}
            </Button>
          </>
        ) : (
          <>
            <div ref={viewport} className="tl-decision-picture">
              <img
                src={url}
                alt={called + ' · ' + title}
                onLoad={() => {
                  setStatus('loaded');
                  onLoaded(true);
                }}
                onError={fail}
              />
              {mark && status === 'loaded' && (
                <svg viewBox={view} aria-hidden="true">
                  <Outline mark={mark} />
                </svg>
              )}
            </div>
            {status === 'loading' ? (
              <p className="small" role="status">
                {D.loading}
              </p>
            ) : (
              <Button
                onClick={() => {
                  setOpen(true);
                  setMarked(true);
                  setZoom(false);
                }}
                size="sm"
              >
                {D.enlarge}
              </Button>
            )}
            <Drawer open={open} onOpenChange={setOpen} title={called} closeLabel={D.close} wide>
              <bdi className="tl-decision-name">{title}</bdi>
              {verification.opinion && (
                <p>
                  {reviewFlow.opinionTitle} · {verification.opinion}
                </p>
              )}
              {mark && (
                <div className="tl-acts">
                  <Button size="sm" onClick={() => setZoom(!zoom)}>
                    {zoom ? D.full : D.zoom}
                  </Button>
                  <Button size="sm" onClick={() => setMarked(!marked)}>
                    {marked ? D.original : D.mark}
                  </Button>
                </div>
              )}
              <div className="tl-decision-picture large">
                {mark ? (
                  <svg viewBox={zoom ? mark.zoom : view} role="img" aria-label={title}>
                    <image
                      href={url}
                      width={mark.width}
                      height={mark.height}
                      preserveAspectRatio="none"
                      onError={fail}
                    />
                    {marked && <Outline mark={mark} />}
                  </svg>
                ) : (
                  <img src={url} alt={photo} onError={fail} />
                )}
              </div>
              <a className="link" href={url} target="_blank" rel="noopener noreferrer">
                {D.newTab}
              </a>
            </Drawer>
          </>
        ))}
      <label className="tl-decision-confirm">
        <input
          type="checkbox"
          checked={checked}
          disabled={disabled || (!!url && status !== 'loaded')}
          onChange={(e) => onCheck(e.currentTarget.checked)}
        />
        <span>{confirm}</span>
      </label>
    </div>
  );
}
