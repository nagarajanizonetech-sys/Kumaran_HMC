import { createContext, useContext, useEffect, useState, type PropsWithChildren } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import type { Department, PortalRole } from '../../types/domain';
import { getAccessToken, getRefreshToken, onAuthExpired, requestJson, setAccessToken, setRefreshToken } from '../api/httpClient';
import { clearChargesCache } from '../charges/chargesService';
import { clearDoctorsCache } from '../doctors/doctorService';
import { clearTemplatesCache } from '../../features/doctors/clinical/bodyRegionTemplates';
import { clearExamTreeCache } from '../../features/doctors/clinical/examCatalogService';
import { clearPastHistoryCatalogCache } from '../../features/doctors/clinical/pastHistoryService';
import { clearDocumentBlobCaches } from '../../utils/format';
import { DATA_MODE } from '../repositories/mode';

export interface AuthUser {
  id: string;
  email: string;
  displayName: string;
  role: PortalRole;
  department?: Department | null;
  mustChangePassword?: boolean;
}

interface LoginResponse {
  accessToken: string;
  tokenType: string;
  refreshToken?: string;
  user: AuthUser;
}

interface AuthContextValue {
  user: AuthUser | null;
  setUser: React.Dispatch<React.SetStateAction<AuthUser | null>>;
  role: PortalRole;
  isLoading: boolean;
  login: (email: string, password: string, preferredRole?: PortalRole) => Promise<AuthUser>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: PropsWithChildren) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(DATA_MODE === 'api');
  const navigate = useNavigate();

  // Try restoring session via existing token or POST /auth/refresh (cookie) then GET /auth/me in API mode
  useEffect(() => {
    if (DATA_MODE !== 'api') {
      const demoRole = sessionStorage.getItem('carehub-demo-role') as PortalRole | null;
      if (demoRole) {
        setUser({
          id: 'demo-user',
          email: demoRole === 'reception' ? 'reception@orthonova.in' : 'doctor@orthonova.in',
          displayName: demoRole === 'reception' ? 'Reception Desk' : 'Dr. M. John',
          role: demoRole,
          department: demoRole === 'reception' ? null : (demoRole as Department),
          mustChangePassword: false,
        });
      } else {
        setUser(null);
      }
      setIsLoading(false);
      return;
    }

    let isMounted = true;
    const restoreSession = async () => {
      try {
        // Step 1: Check if an access token is already saved in session storage
        const existingToken = getAccessToken();
        if (existingToken) {
          try {
            const me = await requestJson<AuthUser>('/auth/me');
            if (isMounted) {
              setUser(me);
              setIsLoading(false);
              return;
            }
          } catch {
            // Access token expired, fall through to refresh
          }
        }

        // If on public routes and no prior token exists, don't probe /auth/refresh to avoid harmless 401 log
        const isPublicPath =
          window.location.pathname === '/' ||
          window.location.pathname === '' ||
          window.location.pathname === '/landing' ||
          window.location.pathname === '/login' ||
          window.location.pathname === '/story' ||
          window.location.pathname === '/specialties' ||
          window.location.pathname === '/services' ||
          window.location.pathname === '/doctors' ||
          window.location.pathname === '/testimonials' ||
          window.location.pathname === '/contact';

        if (!existingToken && isPublicPath) {
          if (isMounted) {
            setUser(null);
            setIsLoading(false);
          }
          return;
        }

        // Step 2: POST /auth/refresh using fallback body refresh token + cookie
        const storedRefreshToken = getRefreshToken();
        const refreshRes = await requestJson<{ accessToken: string; refreshToken?: string; user: AuthUser }>('/auth/refresh', {
          method: 'POST',
          body: storedRefreshToken ? JSON.stringify({ refreshToken: storedRefreshToken }) : undefined,
        });
        setAccessToken(refreshRes.accessToken);
        if (refreshRes.refreshToken) {
          setRefreshToken(refreshRes.refreshToken);
        }

        // Step 3: GET /auth/me to verify user profile
        const me = await requestJson<AuthUser>('/auth/me');
        if (isMounted) setUser(me);
      } catch {
        setAccessToken(null);
        setRefreshToken(null);
        if (isMounted) setUser(null);
      } finally {
        if (isMounted) setIsLoading(false);
      }
    };

    const unsubscribe = onAuthExpired(() => {
      setAccessToken(null);
      setRefreshToken(null);
      clearChargesCache();
      clearDoctorsCache();
      clearTemplatesCache();
      clearExamTreeCache();
      clearPastHistoryCatalogCache();
      clearDocumentBlobCaches();
      sessionStorage.clear();
      setUser(null);
      navigate('/login', { replace: true });
    });

    restoreSession();
    return () => {
      isMounted = false;
      unsubscribe();
    };
  }, [navigate]);

  const login = async (email: string, password: string, preferredRole?: PortalRole): Promise<AuthUser> => {
    if (DATA_MODE === 'mock') {
      const localPart = email.trim().toLowerCase().split('@')[0];
      const role: PortalRole =
        preferredRole ??
        (localPart.includes('reception')
          ? 'reception'
          : localPart.includes('doctor') || localPart.includes('ortho')
          ? 'orthopaedics'
          : 'reception');
      sessionStorage.setItem('carehub-demo-role', role);
      const mockUser: AuthUser = {
        id: 'demo-user',
        email,
        displayName: role === 'reception' ? 'Reception Desk' : 'Dr. M. John',
        role,
        department: role === 'reception' ? null : (role as Department),
      };
      setUser(mockUser);
      return mockUser;
    }

    try {
      const response = await requestJson<LoginResponse>('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email: email.trim(), password }),
      });

      setAccessToken(response.accessToken);
      if (response.refreshToken) {
        setRefreshToken(response.refreshToken);
      }
      setUser(response.user);
      return response.user;
    } catch (apiError) {
      throw apiError;
    }
  };

  const logout = async (): Promise<void> => {
    if (DATA_MODE === 'api') {
      try {
        const storedRefreshToken = getRefreshToken();
        await requestJson('/auth/logout', {
          method: 'POST',
          body: storedRefreshToken ? JSON.stringify({ refreshToken: storedRefreshToken }) : undefined,
        });
      } catch {
        // ignore logout network errors
      }
      setAccessToken(null);
      setRefreshToken(null);
    }
    clearChargesCache();
    clearDoctorsCache();
    clearTemplatesCache();
    clearDocumentBlobCaches();
    sessionStorage.removeItem('carehub-demo-role');
    sessionStorage.clear();
    setUser(null);
    navigate('/login', { replace: true });
  };

  const role = user?.role ?? 'reception';

  return (
    <AuthContext.Provider value={{ user, setUser, role, isLoading, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}

import { ForcedChangePasswordModal } from '../../features/auth/ForcedChangePasswordModal';

export function RouteGuard({ children }: PropsWithChildren) {
  const { user, isLoading, role } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    if (isLoading) return;

    const publicPaths = ['/', '/landing', '/login', '/story', '/specialties', '/services', '/doctors', '/testimonials', '/contact'];
    const isPublic =
      publicPaths.includes(location.pathname) ||
      publicPaths.some((p) => p !== '/' && location.pathname.startsWith(`${p}/`));

    // If logged in staff visits /login, send them straight to their clinical workspace
    if (location.pathname === '/login' && user) {
      const targetPath =
        role === 'reception'
          ? '/reception/dashboard'
          : '/ortho/dashboard';
      navigate(targetPath, { replace: true });
      return;
    }

    if (isPublic) {
      return;
    }

    if (!user) {
      navigate('/login', { replace: true });
      return;
    }

    // Role-based portal protection (applicable to both API and Mock modes)
    if (role === 'reception' && !location.pathname.startsWith('/reception')) {
      navigate('/reception/dashboard', { replace: true });
    } else if (role === 'orthopaedics' && !location.pathname.startsWith('/ortho')) {
      navigate('/ortho/dashboard', { replace: true });
    }
  }, [user, isLoading, role, location.pathname, navigate]);

  if (isLoading) {
    return (
      <div style={{ display: 'flex', minHeight: '100vh', alignItems: 'center', justifyContent: 'center' }}>
        <div style={{ textAlign: 'center', color: '#177E89' }}>
          <p style={{ marginTop: 12, fontWeight: 500 }}>Connecting to OrthoNova Clinic...</p>
        </div>
      </div>
    );
  }

  return (
    <>
      <ForcedChangePasswordModal />
      {children}
    </>
  );
}
