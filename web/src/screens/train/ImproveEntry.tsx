import { useNavigate } from 'react-router-dom';
import { hasTrainedModel } from '../../domain/tasks';
import { learnedNothingNext } from '../../domain/trainingFailure';
import type { Project } from '../../api';
import { Button } from '../../components/Button';
import { training as M } from '../../messages';
import { rounds } from '../../messages.rounds';

/**
 * 첫 모델이 생긴 뒤에만 보이는 고급 입구 하나. 학습 화면과 결과 화면이 같은 것을 쓴다.
 * 고급 안에서 설정해서 학습·모델 목록·후보 시험·화질 개선으로 나뉜다.
 * 사전 학습 파일 없이 학습해 실패했으면 첫 모델이 없어도 보인다: 할 일이 이 안의 모델 목록이나 가중치 설정을 가리킨다.
 */
export function ImproveEntry({ project }: { project: Project }) {
  const navigate = useNavigate();
  const trained = hasTrainedModel(project);
  const installFirst = Boolean(
    learnedNothingNext(project.lastTraining?.failure, false)?.includes(rounds.failure.place),
  );
  if (!trained && !installFirst) return null;
  return (
    <section className="adv-entry" aria-labelledby="improve-title">
      <div>
        <h2 id="improve-title">{trained ? M.improveTitle : rounds.installed.title}</h2>
        <p className="small muted">{trained ? M.improveLead : rounds.installed.lead}</p>
      </div>
      <Button onClick={() => navigate(`/p/${project.id}/train/advanced`)}>{M.improveOpen}</Button>
    </section>
  );
}
