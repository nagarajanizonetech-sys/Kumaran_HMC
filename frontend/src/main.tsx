import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { DemoProvider } from './services/mock/DemoProvider';
import { ToastProvider } from './components/ui/Toast';
import { AuthProvider, RouteGuard } from './services/auth/AuthContext';
import { DATA_MODE } from './services/repositories/mode';
import { App } from './app/App';
import './styles/index.css';
import './features/landing/landing.css';

if (DATA_MODE === 'api' && typeof window !== 'undefined') {
  const obsoleteKeys = [
    'carehub-demo-state-v4',
    'carehub-demo-role',
    'carehub_clinic_charges_master',
    'carehub-body-region-templates-v2',
    'tosh_dismissed_notifs',
  ];
  for (const key of obsoleteKeys) {
    try {
      window.localStorage.removeItem(key);
      window.sessionStorage.removeItem(key);
    } catch {
      // ignore storage errors
    }
  }
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter
      future={{
        v7_startTransition: true,
        v7_relativeSplatPath: true,
      }}
    >
      <AuthProvider>
        <ToastProvider>
          <DemoProvider>
            <RouteGuard>
              <App />
            </RouteGuard>
          </DemoProvider>
        </ToastProvider>
      </AuthProvider>
    </BrowserRouter>
  </React.StrictMode>,
);
