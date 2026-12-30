import { Link } from 'react-router-dom';
import { acceleration } from '../../messages.acceleration';
import { calibration } from '../../messages.calibration';
import { evaluation } from '../../messages.evaluation';
import { drift, field } from '../../messages.field';
import { lineResponse } from '../../messages.lineResponse';
import { area as A, operatingModel, records } from '../../messages.operation';
import { trends } from '../../messages.trends';
import { inspection, modelPackage } from '../../messages';
import { operatePath } from './paths';

export type OperationTab = 'overview' | 'inspect' | 'model' | 'records';
const TABS: OperationTab[] = ['overview', 'inspect', 'model', 'records'];
const PART: Record<OperationTab, string> = {
  overview: '',
  inspect: 'inspect',
  model: 'model',
  records: 'records',
};

/** 주소마다의 화면 제목. 자료를 읽기 전과 읽지 못했을 때도 이 제목을 보인다. */
const TITLES: Record<string, string> = {
  '': A.back,
  drift: drift.title,
  trends: trends.title,
  'line-response': lineResponse.title,
  inspect: inspection.title,
  model: operatingModel.title,
  'model/field': field.title,
  'model/package': modelPackage.title,
  'model/acceleration': acceleration.title,
  'model/calibration': calibration.title,
  'model/evaluation': evaluation.title,
  records: records.title,
};

/** 주소 → 묶음. 변화 감지는 현황, 현장에서 배운 것·모델 패키지는 모델에 속한다. */
export function tabOf(sub: string): OperationTab | null {
  if (sub.startsWith('inspect/')) return 'inspect';
  if (sub.startsWith('model/evaluation/')) return 'model';
  if (!Object.hasOwn(TITLES, sub)) return null;
  if (sub === 'inspect' || sub === 'records') return sub;
  return sub.startsWith('model') ? 'model' : 'overview';
}

export function operationTitle(sub: string): string {
  const base = sub.startsWith('inspect/')
    ? 'inspect'
    : sub.startsWith('model/evaluation/')
      ? 'model/evaluation'
      : sub;
  return TITLES[base] ?? A.title;
}

/** 운영의 네 묶음. 화면을 읽지 못했을 때도 남아 다른 묶음으로 갈 수 있다. */
export function OperationTabs({ projectId, tab }: { projectId: string; tab: OperationTab | null }) {
  return (
    <nav className="subnav op-tabs" aria-label={A.tabsLabel}>
      {TABS.map((t) => (
        <Link
          key={t}
          to={operatePath(projectId, PART[t])}
          aria-current={t === tab ? 'page' : undefined}
        >
          {A.tabs[t]}
        </Link>
      ))}
    </nav>
  );
}
