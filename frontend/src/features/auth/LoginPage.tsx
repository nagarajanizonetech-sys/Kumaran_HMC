import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CalendarCheck,
  ClipboardList,
  Eye,
  EyeOff,
  FileBarChart2,
  Lock,
  Monitor,
  ShieldCheck,
  Stethoscope,
  User,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import type { PortalRole } from '../../types/domain';
import { useToast } from '../../components/ui/Toast';
import { useAuth } from '../../services/auth/AuthContext';
import { DATA_MODE } from '../../services/repositories/mode';
import { OrthoNovaLogo } from '../../components/shared/OrthoNovaLogo';
import './LoginPage.css';

// ─── Credentials (frontend-only demo, no real backend) ────────────────────────
const DEMO_CREDENTIALS: Record<string, { password: string[]; role: PortalRole; displayName: string }> = {
  reception: {
    password: ['reception123', 'admin', '123456', 'reception'],
    role: 'reception',
    displayName: 'Reception Desk',
  },
  'reception@orthonova.in': {
    password: ['reception123', 'admin', '123456', 'reception'],
    role: 'reception',
    displayName: 'Reception Desk',
  },
  doctor: {
    password: ['doctor123', 'admin', '123456', 'doctor'],
    role: 'orthopaedics',
    displayName: 'Dr. M. John',
  },
  'doctor@orthonova.in': {
    password: ['doctor123', 'admin', '123456', 'doctor'],
    role: 'orthopaedics',
    displayName: 'Dr. M. John',
  },
};

type RoleTab = 'reception' | 'orthopaedics';

interface RoleInfo {
  id: RoleTab;
  label: string;
  desc: string;
  defaultEmail: string;
  defaultPass: string;
  hint: string;
  icon: typeof Monitor;
}

const ROLES: RoleInfo[] = [
  {
    id: 'reception',
    label: 'Reception',
    desc: 'Queue, patients & billing',
    defaultEmail: 'reception',
    defaultPass: 'reception123',
    hint: 'Username: reception  |  Password: reception123',
    icon: Monitor,
  },
  {
    id: 'orthopaedics',
    label: 'Doctor',
    desc: 'Consultations & prescriptions',
    defaultEmail: 'doctor',
    defaultPass: 'doctor123',
    hint: 'Username: doctor  |  Password: doctor123',
    icon: Stethoscope,
  },
];

const REMEMBER_STORAGE_KEY = 'orthonova_remember_login';

export function LoginPage() {
  const navigate = useNavigate();
  const toast = useToast();
  const { login } = useAuth();

  const savedPrefs = (() => {
    try {
      const raw = localStorage.getItem(REMEMBER_STORAGE_KEY);
      return raw ? (JSON.parse(raw) as { role?: RoleTab; email?: string; remember?: boolean }) : null;
    } catch {
      return null;
    }
  })();

  const [role, setRole] = useState<RoleTab>(savedPrefs?.role === 'orthopaedics' ? 'orthopaedics' : 'reception');
  const [email, setEmail] = useState(savedPrefs?.email || ROLES[0].defaultEmail);
  const [password, setPassword] = useState('');
  const [showPwd, setShowPwd] = useState(false);
  const [rememberMe, setRememberMe] = useState<boolean>(Boolean(savedPrefs?.remember));
  const [showForgotHelp, setShowForgotHelp] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [loginError, setLoginError] = useState('');
  const isMock = DATA_MODE === 'mock';

  useEffect(() => {
    document.title = 'OrthoNova | Orthopaedic Clinic';
  }, []);

  const handleRoleChange = (nextRole: RoleTab) => {
    setRole(nextRole);
    const info = ROLES.find((r) => r.id === nextRole);
    if (info) setEmail(info.defaultEmail);
    setLoginError('');
    setShowForgotHelp(false);
  };

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoginError('');

    if (!email.trim()) {
      setLoginError('Please enter your username or email.');
      return;
    }
    if (!password.trim()) {
      setLoginError('Please enter your password.');
      return;
    }

    setIsLoading(true);
    try {
      if (rememberMe) {
        try {
          localStorage.setItem(
            REMEMBER_STORAGE_KEY,
            JSON.stringify({ role, email: email.trim(), remember: true })
          );
        } catch {
          // ignore storage errors
        }
      } else {
        try {
          localStorage.removeItem(REMEMBER_STORAGE_KEY);
        } catch {
          // ignore storage errors
        }
      }

      if (isMock) {
        const inputKey = email.trim().toLowerCase();
        const creds = DEMO_CREDENTIALS[inputKey];

        let targetRole: PortalRole = role;
        let displayName = role === 'reception' ? 'Reception Desk' : 'Dr. M. John';

        if (creds) {
          if (!creds.password.includes(password)) {
            throw new Error(`Incorrect password. For ${inputKey}, use password: ${creds.password[0]}`);
          }
          targetRole = creds.role;
          displayName = creds.displayName;
        } else {
          const localPart = inputKey.split('@')[0];
          if (localPart.includes('reception')) {
            targetRole = 'reception';
            displayName = 'Reception Desk';
          } else if (role === 'orthopaedics' || localPart.includes('doctor') || localPart.includes('ortho')) {
            targetRole = 'orthopaedics';
            displayName = 'Dr. M. John';
          } else {
            targetRole = 'reception';
            displayName = 'Reception Desk';
          }
        }

        await login(
          targetRole === 'reception' ? 'reception@orthonova.in' : 'doctor@orthonova.in',
          password,
          targetRole
        );
        toast.push(`Welcome, ${displayName}! Redirecting…`, 'success');
        navigate(targetRole === 'reception' ? '/reception/dashboard' : '/ortho/dashboard', { replace: true });
      } else {
        const user = await login(email, password);
        toast.push(`Welcome, ${user.displayName}!`);
        navigate(user.role === 'reception' ? '/reception/dashboard' : '/ortho/dashboard');
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Login failed. Please try again.';
      setLoginError(msg);
    } finally {
      setIsLoading(false);
    }
  };

  const selectedRole = ROLES.find((r) => r.id === role)!;

  return (
    <div className="on-login-root">
      {/* ── Left Panel: Clinical Photography & Highlights ── */}
      <aside className="on-login-visual">
        <div className="on-login-visual-bg" aria-hidden="true">
          <img
            src="/assets/login-healthcare.jpg"
            alt="OrthoNova clinical workstation and sunlit clinic corridor"
            className="on-login-visual-img"
          />
          <div className="on-login-visual-overlay" />
        </div>

        <div className="on-login-visual-top">
          <button type="button" className="on-login-back-btn" onClick={() => navigate('/')}>
            <ArrowLeft size={15} />
            <span>Back to Clinic Home</span>
          </button>
        </div>

        <motion.div
          className="on-login-visual-bottom"
          initial={{ opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55 }}
        >
          <div className="on-login-showcase-card">
            <div className="on-login-pill">
              <ShieldCheck size={13} />
              <span>OrthoNova Clinical Workspace</span>
            </div>
            <h2>Connected Orthopaedic Care.</h2>
            <p>
              Seamless coordination between front-desk reception, clinical consultations,
              investigations, and patient follow-ups.
            </p>
            <div className="on-login-highlights">
              <div className="on-login-highlight-item">
                <ClipboardList size={15} />
                <span>UHID &amp; Token Queue</span>
              </div>
              <div className="on-login-highlight-item">
                <CalendarCheck size={15} />
                <span>OPD Scheduling</span>
              </div>
              <div className="on-login-highlight-item">
                <Stethoscope size={15} />
                <span>Clinical Assessment &amp; Rx</span>
              </div>
              <div className="on-login-highlight-item">
                <FileBarChart2 size={15} />
                <span>Billing &amp; Reports</span>
              </div>
            </div>
          </div>
        </motion.div>
      </aside>

      {/* ── Right Panel: Clean White Login Form ── */}
      <main className="on-login-form-pane">
        <motion.div
          className="on-login-card"
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45 }}
        >
          <div className="on-login-brand-row">
            <OrthoNovaLogo subtitle="Orthopaedic Clinic" size="md" />
            <button
              type="button"
              className="on-mobile-back-link"
              onClick={() => navigate('/')}
            >
              <ArrowLeft size={14} />
              <span>Home</span>
            </button>
          </div>

          <div className="on-login-header">
            <h1>Welcome Back</h1>
            <p>Sign in to access your OrthoNova clinic portal and patient workspace.</p>
          </div>

          {/* Portal Role Selector */}
          <div className="on-role-grid" role="tablist" aria-label="Select portal role">
            {ROLES.map((item) => {
              const RoleIcon = item.icon;
              const isActive = role === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  className={`on-role-btn${isActive ? ' active' : ''}`}
                  onClick={() => handleRoleChange(item.id)}
                >
                  <div className="on-role-icon-box">
                    <RoleIcon size={17} />
                  </div>
                  <div className="on-role-meta">
                    <strong>{item.label}</strong>
                    <small>{item.desc}</small>
                  </div>
                </button>
              );
            })}
          </div>

          <form className="on-login-form" onSubmit={handleLogin} noValidate>
            <div className="on-login-field">
              <label htmlFor="login-email">Username or Email</label>
              <div className="on-login-input-wrap">
                <User size={16} className="on-login-input-icon" />
                <input
                  id="login-email"
                  type="text"
                  className="on-login-input"
                  placeholder={selectedRole.defaultEmail}
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value);
                    setLoginError('');
                  }}
                  autoComplete="username"
                  spellCheck={false}
                />
              </div>
            </div>

            <div className="on-login-field">
              <label htmlFor="login-password">Password</label>
              <div className="on-login-input-wrap">
                <Lock size={16} className="on-login-input-icon" />
                <input
                  id="login-password"
                  type={showPwd ? 'text' : 'password'}
                  className="on-login-input"
                  placeholder="Enter your password"
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    setLoginError('');
                  }}
                  autoComplete="current-password"
                />
                <button
                  type="button"
                  className="on-login-eye-btn"
                  onClick={() => setShowPwd((prev) => !prev)}
                  aria-label={showPwd ? 'Hide password' : 'Show password'}
                >
                  {showPwd ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            <div className="on-login-options-row">
              <label className="on-remember-label">
                <input
                  type="checkbox"
                  checked={rememberMe}
                  onChange={(e) => setRememberMe(e.target.checked)}
                />
                <span>Remember me</span>
              </label>

              <button
                type="button"
                className="on-forgot-btn"
                onClick={() => setShowForgotHelp((prev) => !prev)}
              >
                Forgot password?
              </button>
            </div>

            {showForgotHelp && (
              <div className="on-forgot-box">
                Please contact your OrthoNova clinic administrator to reset your staff credentials
                {isMock ? ', or use the demo quick-fill option below.' : '.'}
              </div>
            )}

            {loginError && (
              <div className="on-login-error" role="alert">
                <AlertCircle size={16} />
                <span>{loginError}</span>
              </div>
            )}

            <button type="submit" className="on-login-submit" disabled={isLoading}>
              {isLoading ? (
                <>
                  <span className="on-login-spinner" />
                  <span>Signing in…</span>
                </>
              ) : (
                <>
                  <span>Sign in to {selectedRole.label}</span>
                  <ArrowRight size={16} />
                </>
              )}
            </button>

            {isMock && (
              <div className="on-demo-box">
                <div className="on-demo-top">
                  <span className="on-demo-label">Demo Staff Credentials</span>
                  <button
                    type="button"
                    className="on-demo-fill-btn"
                    onClick={() => {
                      setEmail(selectedRole.defaultEmail);
                      setPassword(selectedRole.defaultPass);
                      setLoginError('');
                    }}
                  >
                    Auto-fill
                  </button>
                </div>
                <code className="on-demo-code">{selectedRole.hint}</code>
              </div>
            )}
          </form>

          <p className="on-login-footnote">
            {isMock
              ? 'Demo Mode · Local clinic preview active'
              : 'OrthoNova Orthopaedic Clinic · Encrypted Staff Session'}
          </p>
        </motion.div>
      </main>
    </div>
  );
}
