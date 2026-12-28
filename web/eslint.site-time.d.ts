import type { Linter, Rule } from 'eslint';

export interface SiteTimeException {
  file: string;
  function: string;
  /** 문법으로 드러나지 않는 곳: 그 파일에 있어야 하는 글자 */
  code?: string;
  batch: number | 'stays';
  reason: string;
}
export const exceptions: SiteTimeException[];
export const shared: string[];
export const rule: Rule.RuleModule;
declare const config: Linter.Config;
export default config;
