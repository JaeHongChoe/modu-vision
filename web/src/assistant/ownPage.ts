import { assistantLocal as L } from '../messages.assistantLocal';
import type { AskedQuestion } from '../screens/access/askedQuestion';
import { screenName, screenPath } from './sync';

export interface OwnPageLink {
  to: string;
  label: string;
  /** 한 장씩 확인 화면이나 사진과 이름표 화면이 처음 열 사진 (근거 링크와 같은 형식) */
  state?: { review?: true; photoId: string } | { question: AskedQuestion };
}

const SCREENS = [
  'operate/model',
  'result',
  'settings#second-check',
  'settings#pass-targets',
  'settings#project-members',
  'operate/inspect',
  'data',
  'operate/drift',
] as const;
const hex = (value: unknown): value is string =>
  typeof value === 'string' && /^[a-f0-9]{32}$/.test(value);

const photoId = (value: unknown): value is string =>
  typeof value === 'string' && /^p_[a-f0-9]{32}$/.test(value);
/** 전문가에게 물은 질문. 사진마다 질문이 하나이던 때의 기록에는 뒤의 번호가 없다. */
const questionId = (value: unknown): value is string =>
  typeof value === 'string' && /^expert\/p_[a-f0-9]{32}(\/[a-f0-9]{32})?$/.test(value);

/** 합격 확정·운영 모델 지정처럼 사람이 직접 처리하는 일의 화면. 알 수 없는 값이면 링크를 만들지 않는다. */
export function ownPageLink(project: string | null, place: unknown): OwnPageLink | null {
  if (!project || !place || typeof place !== 'object') return null;
  const { screen, run, photo, decision, photos, open, question } = place as Record<string, unknown>;
  const data = screenPath(project, 'data');
  if (screen === 'data' && Array.isArray(photos) && photos.length && photos.every(photoId))
    return { to: `${data}?show=${photos.join('%2C')}`, label: L.ownPage.photos(photos.length) };
  if (screen === 'data' && photoId(open))
    return { to: data, label: L.ownPage.open, state: { photoId: open } };
  const inspect = screenPath(project, 'operate/inspect');
  if (screen === 'photo')
    return hex(run) && typeof photo === 'number' && Number.isSafeInteger(photo) && photo > 0
      ? {
          to: `${inspect}/${run}`,
          label: L.ownPage.photo,
          state: { review: true, photoId: String(photo) },
        }
      : null;
  if (screen === 'line')
    return hex(decision) ? { to: `${inspect}/line/${decision}`, label: L.ownPage.line } : null;
  if (screen === 'today')
    return questionId(question)
      ? { to: '/', label: L.ownPage.question, state: { question: { project, item: question } } }
      : { to: '/', label: L.reviewItem.today };
  if (screen === 'settings') return { to: `/p/${project}/settings`, label: L.ownPage.settings };
  const known = SCREENS.find((name) => name === screen);
  return known ? { to: screenPath(project, known), label: screenName(known) } : null;
}
