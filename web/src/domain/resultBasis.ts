import { num } from './num';

export interface ResultBasis {
  split?: string | null;
  total?: number | null;
  classification?: boolean;
  sorting?: boolean;
}

export function resultBasis({split,total,classification,sorting}:ResultBasis, met?:boolean) {
  if (split !== 'test' && split !== 'val') return null;
  const what = (split === 'test' ? '시험 사진' : '검증 사진') + (total == null ? ' (장수 미기록)' : ' '+num(total)+'장');
  const selected = classification ? '보관할 학습 회차는 검증 사진으로 골랐으며, ' : '';
  const evidence = sorting || split === 'val' || met === false ? '자동 합격 근거로 쓰지 않습니다' :
    met ? '자동 합격의 저장 평가 기준을 충족합니다' : '자동 합격 근거로 쓸 수 있는지 확인되지 않았습니다';
  return selected+what+'에서 잰 결과는 '+evidence+'.';
}
