import { ApiError } from './types';

/** A lost response can follow a committed write. Domain refusals keep their own code. */
export function isUnknownOutcome(error: unknown): boolean {
  if (!(error instanceof ApiError))
    return error instanceof TypeError || error instanceof SyntaxError;
  return (
    error.code === 'unreachable' ||
    error.code === 'upload_interrupted' ||
    /^http-5\d\d$/.test(error.code)
  );
}
