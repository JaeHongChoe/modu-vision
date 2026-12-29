import * as Dialog from '@radix-ui/react-dialog';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useApi } from '../../api';
import type { UnseenDifference, UnseenDrawing, UnseenMark } from '../../api/generated';
import { Button } from '../../components/Button';
import { MaskCompare, useMaskLayers } from '../../components/MaskCompare';
import { PhotoMarks } from '../../components/PhotoView';
import { useDialogReturnFocus } from '../../components/useDialogReturnFocus';
import { modelNumber } from '../../domain/modelNames';
import { candidateMark } from '../../domain/orientedMarks';
import './unseen.css';

const png = (value?: string | null) => (value ? 'data:image/png;base64,' + value : undefined);
const areas = (marks: UnseenMark[]) =>
  marks.map(({ cls, x, y, w, h, area }) => ({ cls, x, y, w, h, area: area! }));

function Overlay({
  drawing,
  src,
  name,
  truth,
}: {
  drawing: UnseenDrawing;
  src: string;
  name: string;
  truth: boolean;
}) {
  const layers = useMaskLayers(
    truth ? png(drawing.mask) : undefined,
    png(drawing.predicted),
    drawing,
  );
  if (drawing.mask)
    return (
      <>
        <MaskCompare
          src={src}
          alt={name}
          layers={layers}
          classes={[]}
          size={drawing}
          missed={areas(drawing.missed)}
          wrong={areas(drawing.wrong)}
          found={areas(drawing.found)}
          show={{ mask: truth, predicted: true, missed: true, wrong: true, found: true }}
        />
        {layers.notice}
      </>
    );
  return (
    <div className="mask-frame">
      <div
        className="mask-compare"
        style={{ ['--ratio' as string]: String(drawing.width / drawing.height) }}
      >
        <img src={src} alt={name} />
        <PhotoMarks
          marks={[
            ...(truth
              ? drawing.truth.map((b) => candidateMark(b, drawing, { tone: 'accent' }))
              : []),
            ...drawing.found.map((b) =>
              candidateMark(b, drawing, { tone: 'accent', dashed: true }),
            ),
            ...drawing.wrong.map((b) =>
              candidateMark(b, drawing, { tone: 'bad', pattern: 'dotted' }),
            ),
            ...drawing.missed.map((b) => candidateMark(b, drawing, { tone: 'warn', dashed: true })),
          ]}
        />
      </div>
    </div>
  );
}

export function UnseenPhoto({
  projectId,
  models,
  revision,
  differences,
  index,
  onIndex,
  words,
}: {
  projectId: string;
  models: string[];
  revision: string;
  differences: UnseenDifference[];
  index: number;
  onIndex: (i: number | null) => void;
  words: Record<string, string>;
}) {
  const api = useApi().unseen!;
  const row = differences[index]!;
  const [truth, setTruth] = useState(true);
  const returnFocus = useDialogReturnFocus(true);
  const query = useQuery({
    queryKey: ['unseen-drawings', projectId, revision, row.photoId],
    queryFn: () => api.preview(projectId, models, { photoId: row.photoId, revision }),
    gcTime: 0,
    retry: false,
  });
  const drawings = query.data?.drawings;
  const masks = drawings?.[models[0]!]?.mask;
  return (
    <Dialog.Root open onOpenChange={(open) => !open && onIndex(null)}>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay lb-overlay" />
        <Dialog.Content
          className="dialog-base lightbox"
          aria-describedby={undefined}
          onCloseAutoFocus={returnFocus}
          onKeyDown={(event) => {
            if (event.key === 'ArrowLeft' && index > 0) onIndex(index - 1);
            if (event.key === 'ArrowRight' && index + 1 < differences.length) onIndex(index + 1);
          }}
        >
          <div className="lb-head">
            <Dialog.Title className="lb-title">
              {row.name} · {row.defect ? '불량' : '양품'}
            </Dialog.Title>
            <span className="lb-pos">
              {index + 1} / {differences.length}
            </span>
            <span className="sp" />
            <Button size="sm" disabled={!index} onClick={() => onIndex(index - 1)}>
              이전 사진
            </Button>
            <Button
              size="sm"
              disabled={index + 1 === differences.length}
              onClick={() => onIndex(index + 1)}
            >
              다음 사진
            </Button>
            <Button size="sm" onClick={() => onIndex(null)}>
              닫기
            </Button>
          </div>
          {query.isError ? (
            <p role="alert" className="pad">
              비교 표시를 불러오지 못했습니다. 창을 닫고 사진과 판정 기준을 다시 확인하십시오.
            </p>
          ) : drawings ? (
            <>
              <div className="unseen-pair">
                {models.map((id) => {
                  const d = drawings[id]!;
                  return (
                    <section key={id}>
                      <h3>
                        모델 번호 {modelNumber(id)} · {words[row.answers[id]!]} · 놓친 위치{' '}
                        {d.missed.length}곳
                      </h3>
                      <div className="unseen-pane">
                        <Overlay
                          drawing={d}
                          src={
                            '/api/v2/projects/' + projectId + '/photos/' + row.photoId + '/preview'
                          }
                          name={row.name}
                          truth={truth}
                        />
                      </div>
                      <p className="small">
                        정답 · {[...new Set(d.truth.map((m) => m.cls))].join(', ') || '불량 없음'}
                         / 모델 표시 ·{' '}
                        {[...new Set([...d.found, ...d.wrong].map((m) => m.cls))].join(', ') ||
                          '없음'}
                      </p>
                    </section>
                  );
                })}
              </div>
              <div className="lb-foot">
                <label>
                  <input
                    type="checkbox"
                    checked={truth}
                    onChange={(e) => setTruth(e.target.checked)}
                  />{' '}
                  정답 표시
                </label>
                <span className="small">
                  {masks
                    ? '하늘색 정답 · 자홍색 빗금 모델 표시 · 청록색 찾은 위치'
                    : '파란 실선 정답 · 파란 파선 찾은 위치'}{' '}
                  · 주황색 놓친 위치 · 빨간색 잘못 표시한 위치
                </span>
              </div>
            </>
          ) : (
            <p className="pad" role="status">
              두 모델의 표시를 불러오고 있습니다.
            </p>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
