import { type MutationKey, type UseMutationOptions } from '@tanstack/react-query';
import { useMutation } from './cacheWrite';
import { useState } from 'react';

// 새 값을 읽어야 다시 시도할 수 있어도, 거절 사유는 그 전에 표시한다.
export function useMutationWithError<V, T>(options: UseMutationOptions<T, Error, V>) {
  const [failure, setFailure] = useState<{ request: V; error: Error }>();
  const mutation = useMutation({
    ...options,
    onMutate: (...args) => {
      setFailure(undefined);
      return options.onMutate?.(...args);
    },
    onError: (error, request, ...rest) => {
      setFailure({ request, error });
      return options.onError?.(error, request, ...rest);
    },
  });
  const error = failure && failure.request === mutation.variables ? failure.error : mutation.error;
  return {
    ...mutation,
    error,
    isError: error !== null,
    reset: () => {
      setFailure(undefined);
      mutation.reset();
    },
  };
}

type Notice<T> = {
  onSuccess?: (data: T) => void;
  onError?: (error: Error) => void;
};

export type SaveRequest<V, T> = { input: V; tell?: Notice<T> };

/**
 * 알림은 요청에 묶는다. mutate의 두 번째 인자로 넘기면 다시 읽는 동안 늦어지고
 * 화면이 닫히거나 다른 요청이 시작되면 사라진다. 버튼은 다시 읽기가 끝날 때까지 잠근다.
 */
export function useSaveMutation<V, T>(options: {
  mutationFn: (input: V) => Promise<T>;
  mutationKey?: MutationKey;
  retry?: false;
  onSuccess?: (data: T, input: V) => unknown;
  onError?: (error: Error, input: V) => unknown;
  onSettled?: (data: T | undefined, error: Error | null) => unknown;
}) {
  type Request = SaveRequest<V, T>;
  const mutation = useMutationWithError<Request, T>({
    mutationKey: options.mutationKey,
    retry: options.retry,
    gcTime: 0,
    mutationFn: ({ input }: Request) => options.mutationFn(input),
    onSuccess: (data, { input, tell }) => {
      tell?.onSuccess?.(data);
      return options.onSuccess?.(data, input);
    },
    onError: (error, request) => {
      request.tell?.onError?.(error);
      return options.onError?.(error, request.input);
    },
    onSettled: options.onSettled,
  });
  const state = mutation.isIdle
    ? { ...mutation, variables: undefined }
    : { ...mutation, variables: mutation.variables.input };
  return {
    ...state,
    mutateAsync: (input: V) => mutation.mutateAsync({ input }),
    mutate: (input: V, tell?: Notice<T>) => {
      mutation.mutate({ input, tell });
    },
  };
}
