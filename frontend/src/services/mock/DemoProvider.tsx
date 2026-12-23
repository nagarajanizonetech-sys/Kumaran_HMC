import { lazy, Suspense, useContext, type PropsWithChildren } from 'react';
import { ApiDataContext, ApiProvider } from '../api/ApiProvider';
import { DATA_MODE } from '../repositories/mode';
import { MockDataContext } from './mockContext';

const LazyMockDataProvider = lazy(() => import('./MockDataProviderInner'));

export function DemoProvider({ children }: PropsWithChildren) {
  if (DATA_MODE === 'api') {
    return <ApiProvider>{children}</ApiProvider>;
  }
  return (
    <Suspense fallback={null}>
      <LazyMockDataProvider>{children}</LazyMockDataProvider>
    </Suspense>
  );
}

export function useHospitalData() {
  if (DATA_MODE === 'api') {
    const apiContext = useContext(ApiDataContext);
    if (!apiContext) {
      throw new Error('useHospitalData requires an active ApiProvider when running in API mode.');
    }
    return apiContext;
  }

  const mockContext = useContext(MockDataContext);
  if (!mockContext) {
    throw new Error('useHospitalData is available only after the demo provider is active.');
  }
  return mockContext;
}
