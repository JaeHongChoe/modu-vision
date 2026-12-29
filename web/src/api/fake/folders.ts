import type { FolderApi, InspectionInput, InspectionInputPhotos } from '../folders';
import type { InspectionRun } from '../inspection';

type Facts = Partial<InspectionInput & InspectionInputPhotos>;

/** 한 줄에 들어가지 않는 경로 */
const DEEP =
  '/data/공장 공유 드라이브/2공장 3층 외관 검사 라인/2026년 12월 오후 교대/카메라 07 정면과 측면/입고 사진 원본 보관 폴더 (재검사 대상 포함)/최종 확인 전 01/';

/** 이름으로 정한 폴더의 상태. 여기에 없는 이름은 사진 12장이 든 보통 폴더다. */
const FACTS: Record<string, Facts> = {
  '가져온 학습 사진': { photos: 240, training: true, path: DEEP + '학습' },
  '대량 입고': { photos: 5000, photosMore: true, tooMany: true, path: DEEP + '대량' },
  '2공장 3층 외관 검사 라인 오후 교대 카메라 7 입고': {
    photos: 5000,
    photosMore: true,
    tooMany: true,
    path: DEEP + '긴 이름',
  },
  '느린 드라이브': { photos: null, photosMore: true, path: DEEP + '느림' },
  '연결이 끊긴 드라이브': { photos: null, unreadable: true, path: DEEP + '끊김' },
  '응답 없는 드라이브': { photos: null, photosMore: true, unreadable: true, path: DEEP + '무응답' },
  '빈 폴더': { photos: 0 },
};
const factsOf = (name: string): Facts => (Object.hasOwn(FACTS, name) ? (FACTS[name] ?? {}) : {});

/** 서버와 같이 경로는 관리자에게만 준다. */
export const fakeInputs = (names: readonly string[], outputs: readonly string[], admin: boolean) =>
  names.map((name): InspectionInput => {
    const { training = false, unreadable = false, path = `/data/lines/${name}` } = factsOf(name);
    return {
      name,
      path: admin ? path : null,
      unreadable,
      training,
      output: outputs.includes(name),
    };
  });

/** 가짜 서버의 폴더는 이름이 바뀌지 않으므로 이름이 같으면 같은 폴더다. */
export const withOwnOutput = (run: InspectionRun, outputs: readonly string[]): InspectionRun => ({
  ...run,
  ownOutput: run.folder !== null && outputs.includes(run.folder) ? run.folder : null,
  ownOutputMark: run.folder !== null && outputs.includes(run.folder) ? run.folder : null,
});

export function createFakeFolders(speedUp: number): FolderApi {
  return {
    async countFolderPhotos(_projectId, folder) {
      await new Promise((resolve) => setTimeout(resolve, 400 / speedUp));
      const {
        photos = 12,
        photosMore = false,
        tooMany = false,
        unreadable = false,
      } = factsOf(folder);
      return { photos, photosMore, tooMany, unreadable, countedAt: new Date().toISOString() };
    },
  };
}
