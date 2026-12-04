import { useEffect, useState } from 'react';
import { useProjects } from '../../api';

/** 관리자 화면에서 프로젝트 하나를 고른다. 첫 프로젝트가 기본이다. */
export function useProjectPick() {
  const projects = useProjects();
  const [projectId, setProjectId] = useState('');
  useEffect(() => {
    if (!projectId && projects.data?.[0]) setProjectId(projects.data[0].id);
  }, [projects.data, projectId]);
  return { projects: projects.data ?? [], loaded: !projects.isPending, projectId, setProjectId };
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
