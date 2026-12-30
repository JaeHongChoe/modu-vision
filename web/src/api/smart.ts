import type {
  backend__api__v2__smartlabel__Decision as Decision,
  Prompt,
  SmartDecisionResult,
  SmartProposal,
} from './generated';
import type { Http } from './http/client';

export interface SmartTools {
  read(project: string, photo: string): Promise<SmartProposal | null>;
  prompt(project: string, photo: string, body: Prompt): Promise<SmartProposal>;
  decide(
    project: string,
    photo: string,
    proposal: string,
    body: Decision,
  ): Promise<SmartDecisionResult>;
}

export function httpSmart(http: Http): SmartTools {
  const route = (p: string, f: string) =>
    `/projects/${encodeURIComponent(p)}/photos/${encodeURIComponent(f)}/smart-proposal`;
  return {
    read: (p, f) => http.get(route(p, f)),
    prompt: (p, f, b) => http.create('영역 제안이', route(p, f), b),
    decide: (p, f, id, b) => http.post(route(p, f) + '/' + encodeURIComponent(id), b),
  };
}
