import { useMemo, useSyncExternalStore, type PropsWithChildren } from 'react';
import { DATA_MODE } from '../repositories/mode';
import { demoRepository } from './demoRepository';
import type { WsStatus } from '../api/websocketClient';
import { MockDataContext } from './mockContext';

export default function MockDataProviderInner({ children }: PropsWithChildren) {
  const state = useSyncExternalStore(
    demoRepository.subscribe,
    demoRepository.getSnapshot,
    demoRepository.getSnapshot,
  );
  const value = useMemo(
    () => ({ state, repository: demoRepository, mode: DATA_MODE, wsStatus: 'connected' as WsStatus }),
    [state],
  );
  return <MockDataContext.Provider value={value}>{children}</MockDataContext.Provider>;
}
