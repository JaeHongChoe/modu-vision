import { useEffect } from 'react';
import { app } from './messages';

/** 브라우저 탭 제목: "화면 · 프로젝트 · 모두비전". 여러 탭을 열어 두어도 구분된다. */
export function usePageTitle(screen: string, project?: string): void {
  useEffect(() => {
    document.title = [screen, project, app.brandName].filter(Boolean).join(' · ');
  }, [screen, project]);
}
