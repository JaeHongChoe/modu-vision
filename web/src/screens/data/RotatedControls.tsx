import { useProject } from '../../api';
import { useEffect, useMemo, useState } from 'react';
import { ApiError, useSetDirectionEnabled, type Annotation, type Box } from '../../api';
import { Button } from '../../components/Button';
import { Segmented } from '../../components/Segmented';
import {
  clearBoxDirection,
  flipBoxDirection,
  parseAngle,
  rotateBoxBy,
  setBoxAngle,
  toAxisBox,
  toRotatedBox,
  type Size,
} from '../../domain/boxEdit';
import { canHaveDirection, LARGE_STEP, SMALL_STEP } from '../../domain/rotated';
import { countShapes } from '../../domain/boxShape';
import { labelEdit as L } from '../../messages.labeledit';
import { rotated as M } from '../../messages.rotated';

interface Props {
  projectId: string;
  shape: 'axis' | 'rotated';
  onShape: (s: 'axis' | 'rotated') => void;
  box: Box | null;
  size: Size | null;
  directionEnabled: boolean;
  annotations: Record<string, Annotation>;
  disabled: boolean;
  /** 고친 박스를 저장한다 */
  onChange: (next: Box) => void;
}

/** 박스 모양(축 정렬/회전) 한 줄. 그리는 모양을 고르는 핵심 조작이라 측면 위쪽에 둔다. */
export function ShapePicker({
  shape,
  onShape,
  annotations,
}: {
  shape: 'axis' | 'rotated';
  onShape: (s: 'axis' | 'rotated') => void;
  annotations: Record<string, Annotation>;
}) {
  // 두 모양이 섞여 있으면 접지 않고 여기에 적는다. 회전 박스 모델은 섞인 채로 학습할 수 없다.
  const { axis, rotated } = useMemo(() => countShapes(annotations), [annotations]);
  return (
    <>
      <div className="row seg-fit">
        <span className="flabel">{M.shapeLabel}</span>
        <Segmented
          label={M.shapeLabel}
          value={shape}
          onChange={onShape}
          options={[
            { value: 'axis', label: M.shapeAxis },
            { value: 'rotated', label: M.shapeRotated },
          ]}
        />
      </div>
      {axis > 0 && rotated > 0 && (
        <p className="small shape-mix" role="status">
          {L.mixedShapes(axis, rotated)}
        </p>
      )}
    </>
  );
}

/**
 * 회전 박스 도구: 선택한 박스의 각도·머리 방향, 프로젝트의 방향 있음 설정, 모양 설명.
 * 측면 아래의 접힘 안에 있다(핵심 조작을 밀어내지 않게). 회전 박스를 고르면 펼친다.
 */
export function RotatedControls({
  projectId,
  shape,
  box,
  size,
  directionEnabled,
  annotations,
  disabled,
  onChange,
  summary,
}: Omit<Props, 'onShape'> & { summary: string }) {
  const anyRotated = countShapes(annotations, true).rotated > 0;
  const r = box?.rotated;
  const [open, setOpen] = useState(Boolean(r));
  // 회전 박스를 고르면 각도 칸이 보이게 펼친다.
  useEffect(() => {
    if (r) setOpen(true);
  }, [box?.id, Boolean(r)]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <details className="adv" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{summary}</summary>
      <div className="body stack rotated-controls" role="group" aria-label={M.title}>
        {/* 이 도구가 무엇에 적용되는지 제목 바로 아래에 둔다 (사진 번호로 가는 '사진 열기'와 구별). */}
        <p className="small">{box ? M.appliesToSelected : M.appliesNone}</p>
        <p className="small muted">{M.shapeNote[shape]}</p>
        {box && size && !r && (
          <Button size="sm" disabled={disabled} onClick={() => onChange(toRotatedBox(box, size))}>
            {M.toRotated}
          </Button>
        )}

        {box && size && r && (
          <AngleEditor
            box={box}
            size={size}
            disabled={disabled}
            directionEnabled={directionEnabled}
            onChange={onChange}
          />
        )}

        <DirectionSetting
          projectId={projectId}
          enabled={directionEnabled}
          // 방금 그린 회전 박스의 사진은 아직 확인 전이라 anyRotated에 들지 않는다.
          show={anyRotated || shape === 'rotated' || Boolean(r)}
        />
      </div>
    </details>
  );
}

function AngleEditor({
  box,
  size,
  disabled,
  directionEnabled,
  onChange,
}: {
  box: Box;
  size: Size;
  disabled: boolean;
  directionEnabled: boolean;
  onChange: (next: Box) => void;
}) {
  const r = box.rotated;
  const [text, setText] = useState('');
  useEffect(() => {
    if (r) setText(String(r.angle));
  }, [r?.angle, box.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!r) return null;
  const parsed = parseAngle(text);
  const apply = () => {
    if (parsed === null) return;
    const next = setBoxAngle(box, parsed, size);
    setText(String(next.rotated?.angle ?? r.angle));
    if (parsed !== r.angle) onChange(next);
  };
  const directed = r.direction !== undefined && r.direction !== null;
  return (
    <div className="stack">
      <span className="flabel">{M.title}</span>
      <div className="row angle-entry">
        <label>
          <span className="small">{M.angleLabel}</span>
          <input
            className="input angle-input"
            inputMode="decimal"
            value={text}
            aria-invalid={parsed === null}
            disabled={disabled}
            onChange={(e) => setText(e.target.value)}
            onBlur={apply}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault();
                apply();
              }
            }}
          />
        </label>
        <Button size="sm" disabled={disabled || parsed === null} onClick={apply}>
          {M.angleApply}
        </Button>
      </div>
      {parsed === null && <p role="alert">{M.angleInvalid}</p>}
      <p className="small muted">{M.angleHint}</p>
      <div className="angle-steps">
        {(
          [
            [-LARGE_STEP, M.rotateLeft15],
            [-SMALL_STEP, M.rotateLeft1],
            [SMALL_STEP, M.rotateRight1],
            [LARGE_STEP, M.rotateRight15],
          ] as const
        ).map(([delta, label]) => (
          <Button
            key={delta}
            size="sm"
            disabled={disabled}
            aria-label={label}
            onClick={() => onChange(rotateBoxBy(box, delta, size))}
          >
            {delta > 0 ? '+' : '−'}
            {Math.abs(delta)}°
          </Button>
        ))}
      </div>
      {directionEnabled ? (
        <div className="stack">
          <p className="small" role="status">
            {directed ? M.directionState.forward : M.directionState.unset}
          </p>
          {canHaveDirection(r) ? (
            <div className="row">
              <Button
                size="sm"
                disabled={disabled}
                onClick={() => onChange(flipBoxDirection(box, size))}
              >
                {directed ? M.directionFlip : M.directionSet} <kbd>H</kbd>
              </Button>
              {directed && (
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={disabled}
                  onClick={() => onChange(clearBoxDirection(box, size))}
                >
                  {M.directionClear}
                </Button>
              )}
            </div>
          ) : (
            <p className="small muted">{M.directionNoShape}</p>
          )}
        </div>
      ) : (
        <p className="small muted">{M.directionOffBox}</p>
      )}
      <div className="stack">
        <Button
          size="sm"
          variant="ghost"
          disabled={disabled}
          onClick={() => onChange(toAxisBox(box))}
        >
          {M.toAxis}
        </Button>
        <p className="small muted">{M.toAxisNote}</p>
      </div>
    </div>
  );
}

function DirectionSetting({
  projectId,
  enabled,
  show,
}: {
  projectId: string;
  enabled: boolean;
  show: boolean;
}) {
  const save = useSetDirectionEnabled(projectId);
  const operate = useProject(projectId).data?.access?.actions.includes('operate') ?? true;
  if (!operate) return null;
  if (!show) return null;
  return (
    <div className="stack">
      <span className="flabel">{M.directionTitle}</span>
      <label className="check">
        <input
          type="checkbox"
          checked={enabled}
          disabled={save.isPending}
          onChange={(e) => save.mutate(e.target.checked)}
        />
        {save.isPending ? M.directionSaving : M.directionOn}
      </label>
      <p className="small muted">{M.directionLead}</p>
      <p className="small muted">{M.directionLimits}</p>
      {enabled && <p className="small muted">{M.directionOffNote}</p>}
      {save.isError && (
        <p role="alert">
          {save.error instanceof ApiError ? save.error.message : M.directionFailed}
        </p>
      )}
    </div>
  );
}
