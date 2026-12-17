import type { Project } from '../api/types';
import { board } from '../messages';
import { record } from '../messages.record';
import { synthetic } from '../messages.synthetic';

/** 사진 정리 화면에서는 진행 중인 학습을 먼저 안내합니다. 이동 전에 저장하는 절차는 편집기마다 다릅니다. */
export function dataTraining(
  project: Pick<Project, 'access' | 'status'> | undefined,
  experiment = false,
) {
  const operate = Boolean(project && (project.access?.actions.includes('operate') ?? true));
  const active = project?.status === 'training';
  const settings = operate && !active && experiment;
  return {
    operate,
    active,
    settings,
    label: !operate
      ? board.trainingRestricted
      : active
        ? record.trainingOpen
        : settings
          ? synthetic.openExperiment
          : board.next,
    readyNote: active ? board.trainingActive : !operate ? board.trainingRequest : null,
  };
}
