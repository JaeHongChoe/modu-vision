import { useCallback, useState, type ReactNode } from 'react';
import type { InspectionRow, Project } from '../../api';
import { LinkButton } from '../../components/Button';
import { inspectionOutlines } from '../../domain/inspection';
import { reviewNext as RN } from '../../messages.reviewnext';
import { DefectBookPanel, useDefectBook } from '../access/DefectBook';
import { intoView } from './useReviewSteps';

export interface Definition {
  /** 정의나 기준 사진이 하나라도 있다 */
  written: boolean;
  open: boolean;
  toggle: () => void;
  panel: ReactNode;
}

/** 모델이 찾았거나 고른 종류. 그 종류에 적은 것이 없으면(양품 등) 적은 것이 있는 첫 종류를 펼쳐 둔다. */
export function shownClass(row: InspectionRow | null, written: readonly string[]) {
  const found = row && (inspectionOutlines(row).outlines[0]?.cls ?? row.prediction);
  return found && written.includes(found) ? found : written[0];
}

/** 판정하는 자리에서 보는 불량 정의서: 사진 옆 칸에 펼치고, 다음 사진에서도 펼친 대로 둔다. */
export function useDefinition(project: Project, row: InspectionRow | null): Definition {
  const [open, setOpen] = useState(false);
  const book = useDefectBook(project.id).data;
  const written = (book?.classes ?? [])
    .filter((c) => c.definition || c.criteria || c.references.length)
    .map((c) => c.cls);
  const shown = written.length > 0 && open;
  return {
    written: written.length > 0,
    open: shown,
    toggle: useCallback(() => setOpen((was) => !was), []),
    panel: shown ? (
      <div ref={intoView}>
        <DefectBookPanel projectId={project.id} focus={shownClass(row, written)} />
      </div>
    ) : null,
  };
}

/** 확정 단추 옆에서 불량 정의서를 펴고 접는다. */
export function DefinitionToggle({ definition }: { definition: Definition }) {
  if (!definition.written) return null;
  return (
    <div className="decide-definition small">
      <LinkButton aria-expanded={definition.open} onClick={definition.toggle}>
        {definition.open ? RN.bookClose : RN.book}
      </LinkButton>
    </div>
  );
}
