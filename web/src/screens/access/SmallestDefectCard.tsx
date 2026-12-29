import { useEffect, useId, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useSmallestDefect, useStateSmallestDefect } from '../../api/smallestDefect';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { FormError } from '../../components/FormError';
import { smallestDefect as M } from '../../messages.seen';
import '../../styles/seen.css';

export const SMALLEST_DEFECT = 'smallest-defect';
const FOLLOW_MS = 3_000;

/** 프로젝트 설정: 찾아야 하는 가장 작은 불량의 크기. 검토 화면이 필요한 배율을 이 크기에서 셈한다. */
export function SmallestDefectCard({
  projectId,
  painted = false,
}: {
  projectId: string;
  /** 불량을 영역으로 칠하는 프로젝트 */
  painted?: boolean;
}) {
  const id = useId();
  const card = useRef<HTMLDivElement>(null);
  const { data, error } = useSmallestDefect(projectId);
  const [draft, setDraft] = useState<{ text: string; before?: number | null } | null>(null);
  const before = draft?.before === undefined ? (data?.stated ?? null) : draft.before;
  const save = useStateSmallestDefect(projectId, before);
  const [invalid, setInvalid] = useState(false);
  const { hash } = useLocation();
  const asked = hash === `#${SMALLEST_DEFECT}` && data !== undefined;
  // 위의 카드가 늦게 채워지면 이 카드가 아래로 밀린다: 사람이 손대기 전까지 잠시 따라간다.
  useEffect(() => {
    const page = card.current?.parentElement;
    if (!asked || !page) return;
    const watch = new ResizeObserver(() => card.current?.scrollIntoView({ block: 'start' }));
    const stop = () => watch.disconnect();
    watch.observe(page);
    const timer = window.setTimeout(stop, FOLLOW_MS);
    const touches = ['wheel', 'pointerdown', 'keydown'] as const;
    for (const touch of touches) window.addEventListener(touch, stop);
    return () => {
      stop();
      window.clearTimeout(timer);
      for (const touch of touches) window.removeEventListener(touch, stop);
    };
  }, [asked]);
  if (error) return <FormError>{error.message}</FormError>;
  if (!data) return null;
  const text = draft?.text ?? String(data.stated ?? '');
  return (
    <div ref={card} id={SMALLEST_DEFECT}>
      <Card pad className="stack smallest-defect">
        <h2 className="h3">{M.title}</h2>
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            const value = text.trim();
            const pixels = value === '' ? null : Number(value);
            const wrong =
              pixels !== null && !(Number.isInteger(pixels) && pixels >= 1 && pixels <= 10_000);
            setInvalid(wrong);
            if (!wrong)
              save.mutate(pixels, {
                onSuccess: () => setDraft(null),
                onError: () => setDraft({ text }),
              });
          }}
        >
          <div className="field">
            <label className="flabel" htmlFor={id}>
              {M.field}
            </label>
            <div className="row">
              <input
                id={id}
                className="input"
                inputMode="numeric"
                value={text}
                disabled={!data.canEdit || save.isPending}
                aria-invalid={invalid}
                aria-describedby={`${id}-hint`}
                onChange={(e) => {
                  setDraft({ text: e.target.value, before });
                  setInvalid(false);
                  save.reset();
                }}
              />
              {data.canEdit && (
                <Button type="submit" disabled={draft === null || save.isPending}>
                  {M.save}
                </Button>
              )}
              {save.isSuccess && (
                <span className="small muted" role="status">
                  {M.saved}
                </span>
              )}
            </div>
            {invalid && <FormError>{M.invalid}</FormError>}
            {save.error && (
              <FormError>
                {save.error.message}{' '}
                {data.stated == null
                  ? '현재 정한 크기가 없습니다.'
                  : `현재 크기는 ${data.stated}픽셀입니다.`}
              </FormError>
            )}
            <span className="hint" id={`${id}-hint`}>
              {M.help} {M.browserZoom}
            </span>
          </div>
        </form>
        <p className="small">
          {data.labelled ? (
            <>
              {M.labelled(data.labelled.pixels)}
              <Link to={`/p/${projectId}/data`} state={{ photoId: data.labelled.photoId }}>
                {data.labelled.photoName}
              </Link>
            </>
          ) : data.complete ? (
            M.notLabelled
          ) : (
            M.measuring
          )}
        </p>
        {painted && <p className="small muted">{M.notMeasured}</p>}
      </Card>
    </div>
  );
}
