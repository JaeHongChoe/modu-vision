import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '../../components/Button';
import { Pill } from '../../components/Tag';
import { WarningBox } from '../../components/Warning';
import { formatDateTime } from '../../domain/format';
import { operation as M } from '../../messages.operation';
import { DesignateDialog } from './DesignateDialog';
import { operatePath } from './paths';

const F = M.filesChanged;

type Operating = {
  id: string;
  activeModelId?: string | null;
  modelFilesChangedAt?: string | null;
  access?: { canDesignate?: boolean | undefined } | undefined;
};

/** 지정한 뒤에 파일이 바뀐 운영 모델은 다시 지정할 때까지 아무 사진도 판정하지 않는다. */
export const operatingStopped = (project: Operating): boolean =>
  Boolean(project.activeModelId && project.modelFilesChangedAt);

/** 운영 모델의 표시. 판정을 멈춘 모델을 운영 중이라고 하지 않는다. */
export function OperatingPill({ stopped, replace }: { stopped: boolean; replace?: boolean }) {
  if (stopped) return <Pill tone="bad">{F.pill}</Pill>;
  // 검사에 쓰지 말라는 모델이 운영 중이면 합격 색으로 보이지 않는다.
  if (replace) return <Pill tone="warn">{M.currentReplace}</Pill>;
  return <Pill tone="ok">{M.current}</Pill>;
}

/** 바뀐 때와 결과, 다시 지정하는 단추. 지정할 수 없는 사람에게는 요청할 사람을 알린다. */
export function useFilesChangedNotice({
  project,
  changedAt = project.modelFilesChangedAt,
  onClose,
}: {
  project: Operating;
  changedAt?: string | null | undefined;
  onClose?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const canDesignate = project.access?.canDesignate ?? true;
  if (!changedAt || !project.activeModelId) return null;
  const when = formatDateTime(changedAt);
  const title = when ? `${F.title} · ${when}` : F.title;
  const action = canDesignate && (
    <Button size="sm" onClick={() => setOpen(true)}>
      {M.designateAgain}
    </Button>
  );
  return {
    title,
    count: 1,
    action,
    render: (compact: boolean) => (
      <div role="status" data-testid="files-changed">
        <WarningBox
          tone="warn"
          title={compact ? '' : title}
          body={`${F.effect} ${canDesignate ? F.act : F.ask}`}
        >
          {!compact && action}
        </WarningBox>
        <DesignateDialog
          projectId={project.id}
          modelId={open ? (project.activeModelId ?? null) : null}
          onClose={() => {
            setOpen(false);
            onClose?.();
          }}
        />
      </div>
    ),
  };
}

export function FilesChangedNotice(props: Parameters<typeof useFilesChangedNotice>[0]) {
  return useFilesChangedNotice(props)?.render(false) ?? null;
}
/** 오늘 화면의 한 줄: 다시 지정하는 화면으로 간다. */
export function FilesChangedLine({ project }: { project: Operating & { name: string } }) {
  return (
    <p className="held-note" role="status" data-testid="files-changed-line">
      <Pill tone="bad">{F.pill}</Pill>
      <strong className="note-line">{project.name}</strong>
      {F.short}
      <Link to={operatePath(project.id)}>{F.link}</Link>
    </p>
  );
}
