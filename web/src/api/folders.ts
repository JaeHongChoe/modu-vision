import { useQuery } from '@tanstack/react-query';
import { useApi } from './context';
import type { InspectionInput, InspectionInputPhotos } from './generated';

export type { InspectionInput, InspectionInputPhotos };

/** 서버 폴더 하나에 지금 있는 사진 수. 서버 계약: GET /projects/{id}/inspection-folders/photos?folder= */
export interface FolderApi {
  countFolderPhotos(
    projectId: string,
    folder: string,
    mark?: string,
  ): Promise<InspectionInputPhotos>;
}

/**
 * 고른 폴더의 사진 수. 폴더마다 따로 묻고 답을 보관하지 않으므로, 새 폴더를 묻는 동안 다른 폴더의 수나
 * 예전에 센 수가 화면에 남지 않는다.
 */
export function useFolderPhotos(projectId: string, folder: string, mark?: string) {
  const site = useApi().site;
  return useQuery({
    queryKey: ['folderPhotos', projectId, folder, mark],
    queryFn: () => site!.countFolderPhotos(projectId, folder, mark),
    enabled: folder !== '' && site !== undefined,
    gcTime: 0,
  });
}
