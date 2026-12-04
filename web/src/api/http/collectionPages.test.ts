import { expect, it } from 'vitest';
import { Http } from './client';

it('keeps existing filters and reads the remainder of a project collection', async () => {
  const calls: string[] = [];
  const http = new Http({
    fetch: async (input) => {
      const url = new URL(String(input), 'https://team.test');
      calls.push(url.search);
      const offset = Number(url.searchParams.get('offset') ?? 0);
      return Response.json({
        items: Array.from({ length: offset ? 1 : 100 }, (_, i) => i + offset),
      });
    },
  });
  const result = await http.collection<{ items: number[] }>('/projects?filter=active');
  expect(result.items).toEqual(Array.from({ length: 101 }, (_, i) => i));
  expect(calls).toEqual(['?filter=active', '?filter=active&offset=100']);
});
