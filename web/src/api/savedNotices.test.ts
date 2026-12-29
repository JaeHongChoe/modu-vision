import { MutationObserver, QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement } from 'react';
import type * as React from 'react';
import { renderToString } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  useAnomalyChange,
  useAnomalyGroup,
  useBuildModelPackage,
  useDescribeModel,
  usePassTargets,
  useRemoveDuplicates,
  useResolveWrongPhoto,
  useSaveFieldSettings,
  useStartInspection,
} from './hooks';
import { useSetAlertMail } from './alertMailHooks';
import { useSetEnhancementRecipe } from './enhancementHooks';
import {
  useAddAllowedFolder,
  useAddServerFolder,
  useConfirmServerFolder,
  useReleaseReservation,
  useReleaseServerFolder,
  useRemoveAllowedFolder,
  useRemoveServerFolder,
  useRenameServerFolder,
  useSetGpuSettings,
} from './gpuHooks';
import { useUndoLabels } from './labelUndo';
import { useConfigureInferenceKey, useSetWebhook, useStartWatch } from './lineHooks';
import { useSaveLineOriginals } from './lineOriginalsHooks';
import {
  useApplyPhotoInfo,
  useAssignPhotos,
  useExcludePhotos,
  usePurgeExcluded,
  useRestorePhotos,
  useUndoAssignment,
} from './organizeHooks';
import { usePretrainedActions } from './setupHooks';
import { ApiError } from './types';

const { send, inline } = vi.hoisted(() => ({ send: vi.fn(), inline: vi.fn() }));
vi.mock('./context', () => {
  const service = new Proxy({}, { get: () => send });
  const api = new Proxy(
    { site: service, labelUndo: service, organize: service, lineOriginals: service },
    { get: (obj, key) => Reflect.get(obj, key) ?? send },
  );
  return { useApi: () => api };
});

// 화면 안에 직접 쓰는 오류도 실제로 상태 변경을 요청한 시점에 기록한다.
vi.mock('react', async (load) => {
  const react = await load<typeof React>();
  return {
    ...react,
    useState: (initial: unknown) => {
      const [value, set] = react.useState(initial);
      return [
        value,
        (next: unknown) => {
          if (next && typeof next === 'object' && 'error' in next) inline(next.error);
          set(next);
        },
      ];
    },
  };
});

const choice = { modelId: 'm', trial: false };
const cases = [
  ['useAnomalyGroup', useAnomalyGroup, {}, 'plan', 'free'],
  ['useAnomalyChange', useAnomalyChange, { threshold: 0.5 }, 'results'],
  ['useAnomalyChange 거절', useAnomalyChange, { threshold: 0.5 }, 'results', 'error'],
  ['usePassTargets', () => usePassTargets('p', undefined), {}, 'results', 'await'],
  ['useSaveFieldSettings', useSaveFieldSettings, {}, 'fieldSettings', 'awaitError'],
  ['useDescribeModel', useDescribeModel, {}, 'models'],
  ['useRemoveDuplicates', useRemoveDuplicates, {}, 'dataset', 'error'],
  ['useResolveWrongPhoto 거절', useResolveWrongPhoto, {}, 'results', 'inline'],
  ['useSetAlertMail', useSetAlertMail, {}, 'alertMail', 'error'],
  ['useSetEnhancementRecipe', useSetEnhancementRecipe, null, 'enhancementRecipe', 'inline'],
  ['useReleaseReservation', useReleaseReservation, {}, 'serverQueue'],
  ['useSetGpuSettings', useSetGpuSettings, {}, 'gpus', 'free'],
  ['useAddServerFolder', useAddServerFolder, {}, 'serverFolders'],
  ['useRemoveServerFolder', useRemoveServerFolder, {}, 'serverFolders'],
  ['useRenameServerFolder', useRenameServerFolder, {}, 'serverFolders'],
  ['useReleaseServerFolder', useReleaseServerFolder, {}, 'serverFolders'],
  ['useConfirmServerFolder', useConfirmServerFolder, {}, 'serverFolders'],
  ['useAddAllowedFolder', useAddAllowedFolder, {}, 'serverFolders'],
  ['useRemoveAllowedFolder', useRemoveAllowedFolder, 'f', 'serverFolders'],
  ['useUndoLabels', useUndoLabels, { a: 2 }, 'dataset'],
  ['useConfigureInferenceKey', useConfigureInferenceKey, {}, 'inferenceKeys'],
  ['useSetWebhook', useSetWebhook, { url: null }, 'webhook'],
  ['useSetWebhook 거절', useSetWebhook, { url: null }, 'webhook', 'error'],
  [
    'useSaveLineOriginals',
    useSaveLineOriginals,
    { expected: {}, next: {} },
    'lineOriginals',
    'free',
  ],
  ['useApplyPhotoInfo', useApplyPhotoInfo, {}, 'organize'],
  ['useAssignPhotos', useAssignPhotos, {}, 'organize'],
  ['useUndoAssignment', useUndoAssignment, {}, 'organize'],
  ['useExcludePhotos', useExcludePhotos, {}, 'dataset'],
  ['useRestorePhotos', useRestorePhotos, ['a'], 'dataset'],
  ['usePurgeExcluded', usePurgeExcluded, ['a'], 'organize'],
  [
    'usePretrainedActions',
    () => usePretrainedActions({} as never).change,
    { kind: 'discard', upload: {} },
    'pretrainedFiles',
    'inline',
  ],
  ['useStartInspection', () => useStartInspection('p', choice), {}, 'project', 'inline'],
  ['useStartWatch', () => useStartWatch('p', choice), {}, 'project', 'inline'],
  ['useBuildModelPackage', useBuildModelPackage, {}, 'project', 'inline'],
] as const;

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

describe.each([false, true])('새로 읽기 전 알림 (화면 닫음 %s)', (gone) => {
  for (const [name, useSave, input, key, mode] of cases) {
    it(name, async () => {
      const qc = new QueryClient();
      let finish!: () => void;
      const held = new Promise<void>((resolve) => {
        finish = resolve;
      });
      const reading = vi.fn();
      vi.spyOn(qc, 'invalidateQueries').mockImplementation(async (filters) => {
        if (filters?.queryKey?.[0] === key) {
          reading();
          await held;
        }
      });

      // 서버 렌더에는 구독이 없어 직접 연결한다. 닫는 경우에는 응답 전에 구독을 끊는다.
      const mutate = MutationObserver.prototype.mutate;
      let stop!: () => void;
      let settled!: Promise<unknown>;
      vi.spyOn(MutationObserver.prototype, 'mutate').mockImplementation(function (
        this: MutationObserver,
        ...args
      ) {
        stop = this.subscribe(() => {});
        settled = mutate.apply(this, args);
        return settled;
      });

      const error = new ApiError(
        name.startsWith('useResolveWrongPhoto') ? 'revision_conflict' : 'inspection_policy_changed',
        '변경',
      );
      const refused = mode === 'error' || mode === 'inline' || mode === 'awaitError';
      const saved = vi.fn();
      const failed = vi.fn();
      let save!: ReturnType<typeof useSave>;
      function Screen() {
        save = useSave('p');
        return null;
      }
      renderToString(createElement(QueryClientProvider, { client: qc }, createElement(Screen)));
      if (refused) send.mockRejectedValueOnce(error);
      else send.mockResolvedValueOnce({ id: 'p' });
      if (mode === 'await' || mode === 'awaitError') {
        void save.mutateAsync(input as never).then(saved, failed);
      } else if (mode === 'inline') save.mutate(input as never);
      else save.mutate(input as never, { onSuccess: saved, onError: failed });
      if (gone) stop();
      try {
        await vi.waitFor(() => expect(reading).toHaveBeenCalled(), { interval: 1 });
        expect(send).toHaveBeenCalledTimes(1);
        expect(saved).toHaveBeenCalledTimes(refused ? 0 : 1);
        if (refused) expect(mode === 'inline' ? inline : failed).toHaveBeenCalledWith(error);
        else expect(failed).not.toHaveBeenCalled();
        expect(qc.isMutating()).toBe(mode === 'free' || mode?.startsWith('await') ? 0 : 1);
      } finally {
        finish();
        await settled.catch(() => {});
        if (!gone) stop();
        qc.clear();
      }
      expect(saved).toHaveBeenCalledTimes(refused ? 0 : 1);
    });
  }
});
