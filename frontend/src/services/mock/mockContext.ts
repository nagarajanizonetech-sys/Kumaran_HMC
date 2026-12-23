import { createContext } from 'react';
import type { DemoHospitalRepository } from './demoRepository';
import type { DemoState } from '../../types/domain';
import type { DataMode } from '../repositories/mode';
import type { WsStatus } from '../api/websocketClient';

export interface MockDataContextValue {
  state: DemoState;
  repository: DemoHospitalRepository;
  mode: DataMode;
  wsStatus: WsStatus;
}

export const MockDataContext = createContext<MockDataContextValue | null>(null);
