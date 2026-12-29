import { num } from './num';

export interface ResultBasis {
  split?: string | null;
  total?: number | null;
  defectsOnly?: boolean;
  classification?: boolean;
  sorting?: boolean;
}

export function resultBasis(
  { split, total, defectsOnly, classification, sorting }: ResultBasis,
  met?: boolean,
) {
  if (split !== 'test' && split !== 'val') return null;
  const what =
    (split === 'test' ? '시험' : '검증') +
    (defectsOnly ? ' 불량 사진' : ' 사진') +
    (total == null ? ' (장수 미기록)' : ' ' + num(total) + '장');
  const selected = classification ? '보관할 학습 회차는 검증 사진으로 골랐으며, ' : '';
  const evidence =
    sorting || split === 'val' || met === false
      ? '자동 합격 근거로 쓰지 않습니다'
      : met
        ? '자동 합격의 저장 평가 기준을 충족합니다'
        : '자동 합격 근거로 쓸 수 있는지 확인되지 않았습니다';
  return selected + what + '으로 잰 결과는 ' + evidence + '.';
}

/** 화면에 불러온 일부 사진을 전체 평가 장수로 쓰지 않는다. */
export function segmentationBasis(
  split: string | undefined,
  total: number | null | undefined,
  listed: number,
  defects?: number | null,
  good?: number | null,
): ResultBasis {
  if (total != null) return { split, total };
  if (defects != null && good != null) return { split, total: defects + good };
  if (defects != null && defects > listed) return { split, total: defects, defectsOnly: true };
  return { split, total: listed };
}
