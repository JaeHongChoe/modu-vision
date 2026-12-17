import { useState, type ComponentProps } from 'react';
import { usePhotoPage, type Dataset, type Photo } from '../../api';
import type { Mark } from '../../api/types';
import { MaskCompare, useMaskLayers } from '../../components/MaskCompare';
import { maskSource } from '../../components/maskImage';
import { classColor } from '../../domain/mask';
import { rotatedMark } from '../../domain/orientedMarks';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { Tag } from '../../components/Tag';
import { common, lightbox } from '../../messages';
import { PhotoJump } from '../../components/PhotoJump';
import { limited } from '../../messages.access';

const M = limited.photos;
const PAGE = 24;

/** 이름표 칸마다 앞부분을 읽는 편집기와 달리, 읽기 전용에서는 보고 있는 한 쪽만 받습니다. */
export function PhotoGallery({ id }: { id: string }) {
  const [page, setPage] = useState(0);
  const [index, setIndex] = useState<number | null>(null);
  const {
    query,
    dataset,
    first,
    pending,
    total,
    photos: shown,
  } = usePhotoPage(id, page * PAGE, PAGE);
  function open(i: number) {
    setPage(Math.floor(i / PAGE));
    setIndex(i);
  }
  function go(i: number) {
    setPage(i);
    setIndex(null);
  }
  const reset = <Button onClick={() => go(0)}>{M.reset}</Button>;
  if (query.error)
    return (
      <div className="stack">
        <ErrorBlock message={query.error.message} onRetry={() => void query.refetch()} />
        {page !== 0 && <div className="acts">{reset}</div>}
      </div>
    );
  if (!dataset) return <LoadingBlock />;
  if (!shown.length || (!pending && index !== null && index >= first + shown.length))
    return (
      <Card pad className="notice">
        {total === 0 ? (
          <p>{M.empty}</p>
        ) : (
          <>
            <p>{M.changed}</p>
            {reset}
          </>
        )}
      </Card>
    );
  const end = first + shown.length;
  const label = (photo: Photo) => <GalleryLabel dataset={dataset} photo={photo} />;
  return (
    <Card pad className="stack">
      <div className="table-tools">
        <div className="pager">
          <Button size="sm" disabled={pending || first === 0} onClick={() => go(page - 1)}>
            {M.prev}
          </Button>
          <span role="status">{pending ? common.loading : M.range(first + 1, end, total)}</span>
          <Button size="sm" disabled={pending || end >= total} onClick={() => go(page + 1)}>
            {M.next}
          </Button>
        </div>
        {total > PAGE && <PhotoJump key={page} total={total} pending={pending} onOpen={open} />}
      </div>
      <ul className="view-grid" aria-busy={pending}>
        {shown.map((photo, i) => (
          <li key={photo.id}>
            <figure>
              <button
                className="gallery-photo"
                type="button"
                data-photo={photo.id}
                disabled={pending}
                aria-label={lightbox.zoom(photo.file)}
                onClick={() => open(first + i)}
              >
                <img src={photo.url} alt={photo.file} loading="lazy" />
              </button>
              <figcaption>
                <span className="file" title={photo.file}>
                  {photo.file}
                </span>
                <span>{label(photo)}</span>
              </figcaption>
            </figure>
          </li>
        ))}
      </ul>
      {index !== null && (
        <GalleryViewer
          dataset={dataset}
          photos={shown}
          index={index}
          offset={first}
          total={total}
          loadingMore={pending}
          onMaskChanged={() => void query.refetch()}
          onIndex={open}
          onClose={() => setIndex(null)}
        />
      )}
    </Card>
  );
}

type Annotated = { dataset: Dataset; photo: Photo };
function maskKinds(dataset: Dataset, id: string) {
  const mask = dataset.kind === 'segmentation' ? dataset.masks[id] : undefined;
  return mask?.defectPixels
    ? Object.entries(mask.defectPixels)
        .filter(([, n]) => n > 0)
        .map(([name]) => name)
    : undefined;
}

function GalleryLabel({ dataset, photo: { id } }: Annotated) {
  if (dataset.kind === 'classification') {
    return (
      <span className="gallery-label">
        <Tag small>{dataset.labels.find((l) => l.photoIds.includes(id))?.name ?? M.noLabel}</Tag>
      </span>
    );
  }
  const a = dataset.kind === 'detection' ? dataset.annotations[id] : dataset.masks[id];
  const boxes = a && 'boxes' in a ? a.boxes : undefined;
  const names = boxes ? [...new Set(boxes.map((b) => b.cls))] : maskKinds(dataset, id);
  // 가져온 도형과 사람이 확인한 이름표는 구별한다. 팔레트만으로 칠한 영역을 추정하지 않는다.
  return (
    <span className="gallery-label">
      <Tag small>{a?.reviewed ? M.reviewed : M.unreviewed}</Tag>
      {a?.reviewed && names?.length === 0 && <span className="small">{M.good}</span>}
      {names?.length ? (
        <span className="small">
          {dataset.kind === 'segmentation' && names.length > 1
            ? names.map((name) => (
                <span className="gallery-kind" key={name}>
                  <span
                    aria-hidden="true"
                    style={{ backgroundColor: classColor(dataset.classes, name) }}
                  />
                  {name}
                </span>
              ))
            : names.join(' · ')}
          {boxes && ' · ' + M.boxes(boxes.length)}
        </span>
      ) : null}
      {a && !names && 'maskUrl' in a && a.classes.length > 0 && (
        <span className="small">{M.mask}</span>
      )}
    </span>
  );
}

type GalleryProps = Pick<
  ComponentProps<typeof PhotoLightbox>,
  'photos' | 'index' | 'onIndex' | 'onClose' | 'total' | 'loadingMore'
> & { dataset: Dataset; offset: number; onMaskChanged: () => void };
function GalleryViewer({ dataset, onMaskChanged, ...view }: GalleryProps) {
  const [visible, setVisible] = useState(true);
  const [filter, setFilter] = useState<{ id: string; name: string }>();
  const current = view.loadingMore ? undefined : view.photos[view.index - view.offset];
  const info = dataset.kind === 'segmentation' && current ? dataset.masks[current.id] : undefined;
  const painted =
    info &&
    (info.defectPixels
      ? Object.values(info.defectPixels).some((n) => n > 0)
      : info.classes.length > 0);
  const kinds = current ? maskKinds(dataset, current.id) : undefined;
  const multi = !!kinds && kinds.length > 1;
  const selected =
    multi && filter && filter.id === current?.id && kinds.includes(filter.name) ? filter.name : '';
  const src = painted && visible ? maskSource(info) : undefined;
  const layers = useMaskLayers(src, undefined, info, onMaskChanged);
  const marksOf = (photo: Photo): Mark[] => {
    if (dataset.kind !== 'detection' || !visible) return [];
    return (dataset.annotations[photo.id]?.boxes ?? []).map((box) => {
      const style = { tone: 'accent', label: box.cls } as const;
      return box.rotated && photo.original
        ? rotatedMark(box.rotated, photo.original, style)
        : { shape: 'rect', ...box, ...style };
    });
  };
  const overlay =
    dataset.kind === 'segmentation' && src && info
      ? {
          image: (photo: Photo) => (
            <MaskCompare
              src={photo.preview ?? photo.url}
              alt=""
              layers={layers}
              classes={dataset.classes}
              classColors={multi}
              onlyClass={selected}
              maskClasses={info.classes}
              show={{ mask: true, missed: false, wrong: false }}
              size={info}
            />
          ),
        }
      : {};
  return (
    <PhotoLightbox
      {...view}
      marksOf={marksOf}
      caption={(photo) => <GalleryLabel dataset={dataset} photo={photo} />}
      actions={(photo) => {
        const box = dataset.kind === 'detection';
        if (!(box ? dataset.annotations[photo.id]?.boxes.length : painted)) return [];
        const label = box
          ? visible
            ? M.hideBoxes
            : M.showBoxes
          : visible
            ? M.hideMask
            : M.showMask;
        return [
          {
            key: 'annotation',
            label,
            shortcut: 'b',
            pressed: visible,
            onAction: () => setVisible((v) => !v),
          },
        ];
      }}
      {...overlay}
      controls={(photo) =>
        layers.notice ??
        (multi && visible && (
          <label className="gallery-filter small">
            {M.filter}
            <select
              className="input"
              value={selected}
              onChange={(e) => setFilter({ id: photo.id, name: e.target.value })}
            >
              <option value="">{M.allKinds}</option>
              {kinds.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        ))
      }
    />
  );
}
