import type { Page, TestInfo } from '@playwright/test';
import { api, call } from './site-helpers';

// Hosted failures retain text only. Keep the last answer per operation, separate from the
// state observed after the failure. Never include image data, headers or filesystem paths.
const watched = new WeakMap<Page, { base: string; answers: Map<string, unknown> }>();

export function watchTraining(page: Page, id: string): typeof api {
  const base = '/projects/' + id;
  const answers = new Map<string, unknown>();
  watched.set(page, { base, answers });
  const prefix = '/api/v2' + base;
  page.on('response', async (response) => {
    const path = new URL(response.url()).pathname;
    if (!path.startsWith(prefix)) return;
    const part = path.slice(prefix.length);
    if (
      part &&
      !/^\/(training|jobs\/[^/]+|models|models\/[^/]+\/results|enhancement\/audit|inspections(\/[^/]+)?)$/.test(
        part,
      )
    )
      return;
    const key = `page ${response.request().method()} ${part}`;
    const answer: { status: number; body?: unknown } = { status: response.status() };
    answers.set(key, answer);
    answer.body = await response.json().catch(() => null);
  });
  return async <T>(path: string, json?: unknown, method?: string) => {
    const answer = await api<T>(path, json, method);
    answers.set('test ' + path.slice(base.length), answer);
    return answer;
  };
}

export async function reportTraining({ page }: { page: Page }, info: TestInfo) {
  const seen = watched.get(page);
  if (!seen || info.status === info.expectedStatus) return;
  const { answers, base } = seen;
  // Include nested candidate jobs, model IDs and the fields these three cases assert.
  const fields = `status body id kind state stage epoch step failure code error message
    latestJob latestSearchId latestModelId activeModelId modelId jobId candidates progress
    engineStage searchId validation items validationOnly unreadResults splitCounts testPhotoUses
    metrics test val train total missed trial verdict reason reasons before after newMisses
    recoveredMisses changed recommended preview sweep threshold currentThreshold passCandidateDefects
    passCandidate falseRejects correct split photoCount`.split(/\s+/);
  const log = (key: string, value: unknown) =>
    console.error(base, key, JSON.stringify(value, fields));
  for (const [key, answer] of answers) log(key, answer);
  const read = async (path: string) => {
    try {
      const { status, body } = await call<{ latestSearchId?: string; latestJob?: { id: string } }>(
        base + path,
        { signal: AbortSignal.timeout(5000) },
      );
      log('after ' + path, { status, body });
      return body;
    } catch (error) {
      console.error('after', path, String(error));
    }
  };
  const [project] = await Promise.all([read(''), read('/models')]);
  const jobs = new Set([project?.latestSearchId, project?.latestJob?.id]);
  await Promise.all([...jobs].map((job) => job && read('/jobs/' + job)));
}
