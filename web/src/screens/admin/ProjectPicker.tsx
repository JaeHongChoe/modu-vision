import { useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useProjects } from '../../api';
import { useLastInspected } from '../../api/homeHooks';
import { withProject } from './recordsAddress';

/** 처음 열 때 고르는 프로젝트: 마지막으로 검사한 것, 없으면 목록의 첫째. 정해지기 전에는 undefined */
export function useFirstProject(projects: { id: string }[], wanted: boolean) {
  const last = useLastInspected(wanted);
  if (!wanted || last === undefined) return undefined;
  return projects.find((p) => p.id === last)?.id ?? projects[0]?.id;
}

/** 처음 열 때만 그 프로젝트를 주소에 적는다. 사라진 프로젝트를 다른 것으로 바꾸지 않는다. */
export function useProjectPick() {
  const query = useProjects();
  const [params, setParams] = useSearchParams();
  const projects = query.isSuccess ? query.data : [];
  const requested = params.get('project');
  const first = useFirstProject(projects, requested === null);
  useEffect(() => {
    if (requested === null && first) setParams(withProject(params, first), { replace: true });
  }, [requested, first, params, setParams]);
  const projectId = projects.find((p) => p.id === requested)?.id ?? '';
  return {
    query,
    projects,
    projectId,
    missing: query.isSuccess && requested !== null && !projectId,
    setProjectId: (id: string) => {
      if (id) setParams(withProject(params, id), { replace: true });
    },
  };
}

export function ProjectPicker({
  label,
  projects,
  value,
  onChange,
}: {
  label: string;
  projects: { id: string; name: string }[];
  value: string;
  onChange: (id: string) => void;
}) {
  return (
    <label className="row">
      <span className="small">{label}</span>
      <select className="select" value={value} onChange={(e) => onChange(e.target.value)}>
        {projects.map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </select>
    </label>
  );
}
