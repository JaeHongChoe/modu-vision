import type { ExchangeApi } from './exchange';
import type { LifecycleApi, ReportsApi } from './lifecycle';
import type { LineApi } from './line';
import type { ReadingApi } from './reading';
import type { GpuApi } from './gpu';
import type { SyntheticApi } from './synthetic';
import type { EnhancementApi } from './enhancement';
import type { AlertMailApi } from './alertMail';
import type { SetupApi } from './setup';
import type { RegionApi } from './region';
import type { FolderApi } from './folders';

/** 사진과 이름표·만들기·확인하고 쓰기의 세 화면에 들어가지 않는 서버 기능. 서버가 제공할 때만 있다. */
export type SiteApi = ExchangeApi &
  LifecycleApi &
  ReportsApi &
  LineApi &
  ReadingApi &
  GpuApi &
  SyntheticApi &
  EnhancementApi &
  AlertMailApi &
  SetupApi &
  RegionApi &
  FolderApi;
