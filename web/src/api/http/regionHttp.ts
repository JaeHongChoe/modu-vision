import type { InspectionRegionState, RegionApi } from '../region';
import type { Http } from './client';

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}`;

export function createHttpRegion(http: Http): RegionApi {
  return {
    getInspectionRegion: (projectId) =>
      http.get<InspectionRegionState>(`${base(projectId)}/inspection-region`),
    setInspectionRegion: (projectId, body) =>
      http.json<InspectionRegionState>(`${base(projectId)}/inspection-region`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    regionPreviewUrl: (projectId, photoId) =>
      http.url(`${base(projectId)}/photos/${encodeURIComponent(photoId)}/region-preview.jpg`),
  };
}
