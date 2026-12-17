/** 운영 영역의 주소. 네 묶음: 현황(/operate), 검사(/operate/inspect), 모델(/operate/model), 기록(/operate/records). */
export const operatePath = (projectId: string, part = '') =>
  `/p/${projectId}/operate${part ? `/${part}` : ''}`;

/**
 * 결과 아래에 있던 주소를 운영의 새 주소로. 옮기지 않은 주소면 null.
 * 폴더 검사·실시간 검사·검사 하나 → 검사, 현장에서 배운 것·모델 패키지 → 모델, 변화 감지 → 현황.
 */
export function movedFromResult(projectId: string, sub: string): string | null {
  if (sub === 'inspect' || sub.startsWith('inspect/')) return operatePath(projectId, sub);
  if (sub === 'field' || sub === 'package') return operatePath(projectId, `model/${sub}`);
  if (sub === 'drift') return operatePath(projectId, 'drift');
  return null;
}
