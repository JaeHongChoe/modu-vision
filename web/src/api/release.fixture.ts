import { createElement, type ReactNode } from 'react';
import { ReleaseValue } from './release';

/** 시험에서만: 라인 연동과 자동 합격을 여는 버전의 화면. 감싸지 않으면 나가는 값대로 둘 다 닫혀 있다. */
export const opened = (node: ReactNode) =>
  createElement(ReleaseValue, { value: { line: true, automaticPass: true } }, node);
