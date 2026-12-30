import { useState } from 'react';
import { newPhotoAsk, photoToCheck } from '../api/photoAsk';
import { Button } from '../components/Button';
import { assistantLocal as L } from '../messages.assistantLocal';
import type { Drawing } from './approvalPreview';

export function BoxDrawing({
  project,
  id,
  drawing,
  onLoaded,
}: {
  project: string;
  id: string;
  drawing: Drawing;
  onLoaded: (ready: boolean) => void;
}) {
  const [ask] = useState(newPhotoAsk);
  const [failed, setFailed] = useState(false);
  const [selected, select] = useState<number | null>(null);
  const { name, width, height, marks, removed } = drawing;
  const fail = () => {
    onLoaded(false);
    setFailed(true);
  };
  if (failed)
    return (
      <p className="tl-note" role="alert">
        사진을 열 수 없거나 크기가 달라 박스를 표시할 수 없습니다. 사진과 이름표에서 다시
        확인하십시오.
      </p>
    );
  return (
    <div className="ap-targets">
      <bdi className="tl-decision-name">{name || L.unnamed.photo}</bdi>
      <b>
        저장할 박스 {marks.length}개 · 삭제할 박스 {removed}개
      </b>
      <div className="ap-proposal-mark" style={{ aspectRatio: width + '/' + height }}>
        <img
          src={photoToCheck(
            '/api/v2/projects/' + encodeURIComponent(project) + '/photos/' + id + '/preview',
            ask,
          )}
          alt={'저장할 박스 · ' + (name || L.unnamed.photo)}
          onError={fail}
          onLoad={({ currentTarget: img }) => {
            const ratio = Math.min(1, 2048 / Math.max(width, height));
            if (
              Math.abs(img.naturalWidth - width * ratio) > 1 ||
              Math.abs(img.naturalHeight - height * ratio) > 1
            )
              fail();
            else onLoaded(true);
          }}
        />
        <svg viewBox={'0 0 ' + width + ' ' + height} aria-hidden="true">
          {marks.map(({ points }, i) => (
            <g key={i} opacity={selected === null || selected === i ? 1 : 0.15}>
              <polygon points={points.join(' ')} />
              <polygon points={points.join(' ')} />
              <text
                x={points.reduce((s, p) => s + p[0], 0) / 4}
                y={points.reduce((s, p) => s + p[1], 0) / 4}
                textAnchor="middle"
                dominantBaseline="central"
                fontSize={Math.max(width, height) / 16}
                stroke="var(--stage)"
                strokeWidth={Math.max(width, height) / 120}
                paintOrder="stroke"
                fill="var(--on-photo)"
              >
                {i + 1}
              </text>
            </g>
          ))}
        </svg>
      </div>
      <div className="tl-acts">
        {marks.map(({ cls }, i) => (
          <Button
            key={i}
            size="sm"
            aria-pressed={selected === i}
            onClick={() => select(selected === i ? null : i)}
          >
            {i + 1} · {cls}
          </Button>
        ))}
      </div>
    </div>
  );
}
