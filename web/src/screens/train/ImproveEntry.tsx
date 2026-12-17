import { useNavigate } from 'react-router-dom';
import { hasTrainedModel } from '../../domain/tasks';
import type { Project } from '../../api';
import { Button } from '../../components/Button';
import { training as M } from '../../messages';

/**
 * 첫 모델이 생긴 뒤에만 보이는 고급 입구 하나. 학습 화면과 결과 화면이 같은 것을 쓴다.
 * 고급 안에서 설정해서 학습·모델 목록·후보 시험·화질 개선으로 나뉜다.
 */
export function ImproveEntry({ project }: { project: Project }) {
  const navigate = useNavigate();
  if (!hasTrainedModel(project)) return null;
  return (
    <section className="adv-entry" aria-labelledby="improve-title">
      <div>
        <h2 id="improve-title">{M.improveTitle}</h2>
        <p className="small muted">{M.improveLead}</p>
      </div>
      <Button onClick={() => navigate(`/p/${project.id}/train/advanced`)}>{M.improveOpen}</Button>
    </section>
  );
}
