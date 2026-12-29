import type { FolderApi, InspectionInputPhotos } from '../folders';
import type { Http } from './client';

export function createHttpFolders(http: Http): FolderApi {
  return {
    countFolderPhotos: (projectId, folder, mark) =>
      http.get<InspectionInputPhotos>(
        `/projects/${encodeURIComponent(projectId)}/inspection-folders/photos?folder=${encodeURIComponent(folder)}${mark ? `&folderMark=${encodeURIComponent(mark)}` : ''}`,
      ),
  };
}
