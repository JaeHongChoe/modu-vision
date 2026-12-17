import type { Project } from '../../api';
import { WarningBox } from '../../components/Warning';
import { operation as M } from '../../messages.operation';

export function InspectionHistoryWarning({
  project,
}: {
  project: Pick<Project, 'name' | 'unlinkedInspections'>;
}) {
  if (!project.unlinkedInspections) return null;
  return (
    <div role="alert">
      <WarningBox
        tone="warn"
        title={M.unlinkedTitle(project.name, project.unlinkedInspections)}
        body={M.unlinkedBody}
      />
    </div>
  );
}
