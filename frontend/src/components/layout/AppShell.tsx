import { useEffect, useMemo, useRef, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { Bell, CalendarClock, Check, CheckCheck, ChevronLeft, ChevronRight, ClipboardList, Clock3, CreditCard, FileBarChart2, History, LayoutDashboard, LogOut, Menu, MessageCircle, Pill, ScrollText, Search, Settings, Stethoscope, UserRound, Users, X } from 'lucide-react';
import { timeLabel, dateLabel } from '../../utils/format';
import { WhatsAppIcon } from '../ui/Icons';
import type { LucideIcon } from 'lucide-react';
import type { Patient, PortalRole } from '../../types/domain';
import { useHospitalData } from '../../services/mock/DemoProvider';
import { useAuth } from '../../services/auth/AuthContext';
import { useToast } from '../ui/Toast';
import { matchesPatient } from '../../utils/patientSearch';

interface NavItem { label: string; to: string; icon: LucideIcon; }
const navByRole: Record<PortalRole, NavItem[]> = {
  reception: [
    { label: 'Dashboard', to: '/reception/dashboard', icon: LayoutDashboard },
    { label: 'Queue', to: '/reception/queue', icon: ClipboardList },
    { label: 'All Patients', to: '/reception/patients', icon: Users },
    { label: 'Payments & Invoices', to: '/reception/billing', icon: CreditCard },
    { label: 'Follow-ups', to: '/reception/follow-ups', icon: MessageCircle },
    { label: 'Reports', to: '/reception/reports', icon: FileBarChart2 },
    { label: 'Activity History', to: '/reception/audit', icon: ScrollText },
    { label: 'Settings', to: '/reception/settings', icon: Settings },
  ],
  orthopaedics: [
    { label: 'Dashboard', to: '/ortho/dashboard', icon: LayoutDashboard },
    { label: 'Patients', to: '/ortho/patients', icon: Users },
    { label: 'Consultation', to: '/ortho/consultation', icon: Stethoscope },
    { label: 'Medicines', to: '/ortho/medicines', icon: Pill },
    { label: 'Charges', to: '/ortho/charges', icon: CreditCard },
    { label: 'Follow-ups', to: '/ortho/follow-ups', icon: MessageCircle },
    { label: 'Reports', to: '/ortho/reports', icon: FileBarChart2 },
    { label: 'Visit History', to: '/ortho/history', icon: History },
    { label: 'Activity History', to: '/ortho/audit', icon: ScrollText },
  ],
};
const roleInfo: Record<PortalRole, { label: string; identity: string; name: string }> = {
  reception: { label: 'Reception', identity: 'Front desk · Patient services', name: 'Priya Sharma' },
  orthopaedics: { label: 'Orthopaedics', identity: 'Orthopaedic department', name: 'Dr. M. John' },
};
const routeBase: Record<PortalRole, string> = { reception: '/reception', orthopaedics: '/ortho' };

function roleFromPath(path: string): PortalRole {
  if (path.startsWith('/ortho')) return 'orthopaedics';
  return 'reception';
}

export function AppShell() {
  const location = useLocation();
  const navigate = useNavigate();
  const { state, repository, wsStatus } = useHospitalData() as any;
  const { user, logout } = useAuth();
  const toast = useToast();
  const role = roleFromPath(location.pathname);
  const baseInfo = roleInfo[role];
  const info = {
    label: baseInfo.label,
    identity: baseInfo.identity,
    name: user?.displayName || baseInfo.name,
  };
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const mobileMenuButtonRef = useRef<HTMLButtonElement>(null);
  const sidebarRef = useRef<HTMLElement>(null);
  const searchContainerRef = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState('');
  const [searchFocused, setSearchFocused] = useState(false);
  const [showAlerts, setShowAlerts] = useState(false);
  const [activeNotifTab, setActiveNotifTab] = useState<'all' | 'reminder' | 'queue'>('all');
  const notificationWrapRef = useRef<HTMLDivElement>(null);

  const [readKeys, setReadKeys] = useState<Set<string>>(() => new Set());
  const [dismissedKeys, setDismissedKeys] = useState<Set<string>>(() => new Set());

  useEffect(() => {
    let active = true;
    if (!user || !repository?.getNotificationState) {
      setReadKeys(new Set());
      setDismissedKeys(new Set());
      return;
    }
    repository
      .getNotificationState()
      .then((res: { readKeys?: string[]; dismissedKeys?: string[] }) => {
        if (!active) return;
        setReadKeys(new Set(res?.readKeys ?? []));
        setDismissedKeys(new Set(res?.dismissedKeys ?? []));
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [user?.id, repository]);

  // Handle clicking outside the notification popover
  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (notificationWrapRef.current && !notificationWrapRef.current.contains(e.target as Node)) {
        setShowAlerts(false);
      }
    }
    if (showAlerts) {
      document.addEventListener('mousedown', handleClickOutside);
      return () => document.removeEventListener('mousedown', handleClickOutside);
    }
  }, [showAlerts]);

  // Compute live clinic notifications & follow-up reminders
  const liveNotifications = useMemo(() => {
    const list: Array<{
      id: string;
      type: 'reminder' | 'queue';
      title: string;
      subtitle: string;
      path: string;
      patientName?: string;
      doctorName?: string;
      dateStr?: string;
      phone?: string;
      followUpId?: string;
    }> = [];

    const todayStr = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' });

    // 1. Follow-up reminders
    const followUps = state?.followUps || [];
    const relevantFollowUps = followUps.filter((item: any) => {
      if (role !== 'reception' && item.department !== role) return false;
      return item.status !== 'Completed' && item.status !== 'Cancelled';
    });

    for (const fu of relevantFollowUps) {
      const patient = (state?.patients || []).find((p: any) => p.id === fu.patientId);
      const isPast = fu.date < todayStr;
      const isToday = fu.date === todayStr;
      const needsReminder = fu.reminderStatus !== 'Sent';

      if (isPast || isToday || needsReminder) {
        const stateTag = isPast ? 'overdue' : isToday ? 'due_today' : 'upcoming';
        const timingBadge = isPast ? 'Overdue' : isToday ? 'Due Today' : `Due ${fu.date}`;
        list.push({
          id: `followup:${fu.id}:${stateTag}`,
          type: 'reminder',
          title: `Follow-up: ${patient?.fullName || 'Patient'}`,
          subtitle: `${timingBadge} · ${fu.doctor} · Reminder: ${fu.reminderStatus}`,
          path: role === 'reception' ? '/reception/follow-ups' : '/ortho/follow-ups',
          patientName: patient?.fullName,
          doctorName: fu.doctor,
          dateStr: fu.date,
          phone: patient?.phone,
          followUpId: fu.id,
        });
      }
    }

    // 2. Queue waiting patients
    const queue = state?.queue || [];
    const waitingQueue = queue.filter((item: any) => {
      if (role !== 'reception' && item.department !== role) return false;
      return item.status === 'Waiting';
    });

    for (const q of waitingQueue) {
      const patient = (state?.patients || []).find((p: any) => p.id === q.patientId);
      list.push({
        id: `queue:${q.id}:waiting`,
        type: 'queue',
        title: `Waiting: ${patient?.fullName || 'Patient'} (${q.token})`,
        subtitle: `Orthopaedics · ${q.visitType} · ${q.arrivalAt ? timeLabel(q.arrivalAt) : 'Arrived'}`,
        path: role === 'reception' ? '/reception/queue' : '/ortho/consultation',
      });
    }

    return list;
  }, [state?.followUps, state?.queue, state?.patients, role]);

  const visibleNotifications = useMemo(
    () => liveNotifications.filter((n) => !dismissedKeys.has(n.id)),
    [liveNotifications, dismissedKeys],
  );

  const unreadCount = useMemo(() => {
    return visibleNotifications.filter((n) => !readKeys.has(n.id)).length;
  }, [visibleNotifications, readKeys]);

  const markAsRead = async (keys: string[]) => {
    if (!keys.length) return;
    const prevRead = new Set(readKeys);
    setReadKeys((prev) => {
      const next = new Set(prev);
      for (const k of keys) next.add(k);
      return next;
    });
    if (!repository?.markNotificationsRead) return;
    try {
      const res = await repository.markNotificationsRead(keys);
      setReadKeys(new Set(res.readKeys));
      setDismissedKeys(new Set(res.dismissedKeys));
    } catch (err) {
      setReadKeys(prevRead);
      toast.push(err instanceof Error ? err.message : 'Could not mark notification as read.', 'error');
    }
  };

  const dismissNotification = async (id: string) => {
    const prevRead = new Set(readKeys);
    const prevDismissed = new Set(dismissedKeys);
    setReadKeys((prev) => new Set(prev).add(id));
    setDismissedKeys((prev) => new Set(prev).add(id));
    if (!repository?.dismissNotifications) return;
    try {
      const res = await repository.dismissNotifications([id]);
      setReadKeys(new Set(res.readKeys));
      setDismissedKeys(new Set(res.dismissedKeys));
    } catch (err) {
      setReadKeys(prevRead);
      setDismissedKeys(prevDismissed);
      toast.push(err instanceof Error ? err.message : 'Could not dismiss notification.', 'error');
    }
  };

  const markAllAsRead = async () => {
    const keys = visibleNotifications.filter((n) => !readKeys.has(n.id)).map((n) => n.id);
    await markAsRead(keys);
  };

  const clearAllNotifications = async () => {
    const keys = visibleNotifications.map((n) => n.id);
    if (!keys.length) return;
    const prevRead = new Set(readKeys);
    const prevDismissed = new Set(dismissedKeys);
    setReadKeys((prev) => {
      const next = new Set(prev);
      for (const k of keys) next.add(k);
      return next;
    });
    setDismissedKeys((prev) => {
      const next = new Set(prev);
      for (const k of keys) next.add(k);
      return next;
    });
    if (!repository?.clearAllNotifications) return;
    try {
      const res = await repository.clearAllNotifications(keys);
      setReadKeys(new Set(res.readKeys));
      setDismissedKeys(new Set(res.dismissedKeys));
    } catch (err) {
      setReadKeys(prevRead);
      setDismissedKeys(prevDismissed);
      toast.push(err instanceof Error ? err.message : 'Could not clear notifications.', 'error');
    }
  };

  const handleQuickWhatsApp = async (e: React.MouseEvent, item: any) => {
    e.stopPropagation();
    if (!item.followUpId) return;

    const patientName = item.patientName || 'Patient';
    const doctorName = item.doctorName || 'our specialist';
    const dateFormatted = item.dateStr ? dateLabel(`${item.dateStr}T00:00:00`) : 'the scheduled date';
    const clinicName = 'OrthoNova Clinic';
    const message = `Hello ${patientName},\n\nThis is a friendly reminder from ${clinicName} for your upcoming follow-up appointment with ${doctorName} on ${dateFormatted}.\n\nPlease let us know if you need to reschedule. Thank you!`;

    const rawDigits = (item.phone || '').replace(/\D/g, '');
    let cleanPhone = rawDigits;
    if (rawDigits.length === 10) cleanPhone = `91${rawDigits}`;

    if (cleanPhone) {
      window.open(`https://wa.me/${cleanPhone}?text=${encodeURIComponent(message)}`, '_blank', 'noopener,noreferrer');
    }

    try {
      if (repository?.updateFollowUp) {
        await repository.updateFollowUp(item.followUpId, { reminderAction: 'send', reminderStatus: 'Sent' });
      }
    } catch {}

    dismissNotification(item.id);
  };

  const filteredNotifs = useMemo(() => {
    if (activeNotifTab === 'reminder') return visibleNotifications.filter((n) => n.type === 'reminder');
    if (activeNotifTab === 'queue') return visibleNotifications.filter((n) => n.type === 'queue');
    return visibleNotifications;
  }, [visibleNotifications, activeNotifTab]);
  const links = navByRole[role];
  const title = useMemo(() => links.find((item) => location.pathname === item.to || (item.to.endsWith('/consultation') && location.pathname.startsWith(`${item.to}/`)))?.label ?? info.label, [info.label, links, location.pathname]);

  // Keep query in sync if URL contains q on patients page
  useEffect(() => {
    const searchParams = new URLSearchParams(location.search);
    const q = searchParams.get('q');
    if (q !== null && location.pathname.includes('/patients')) {
      setQuery(q);
    }
  }, [location.pathname, location.search]);

  useEffect(() => {
    setMobileOpen(false);
    setShowAlerts(false);
    setSearchFocused(false);
    window.scrollTo({ top: 0, behavior: 'smooth' });
    document.documentElement.scrollTo({ top: 0, behavior: 'smooth' });
    document.body.scrollTo({ top: 0, behavior: 'smooth' });
    const mainCol = document.querySelector('.main-column');
    if (mainCol) mainCol.scrollTo({ top: 0, behavior: 'smooth' });
  }, [location.pathname]);

  // Handle outside click to close search popup
  useEffect(() => {
    const handleOutsideClick = (event: MouseEvent) => {
      if (searchContainerRef.current && !searchContainerRef.current.contains(event.target as Node)) {
        setSearchFocused(false);
      }
    };
    document.addEventListener('mousedown', handleOutsideClick);
    return () => document.removeEventListener('mousedown', handleOutsideClick);
  }, []);

  useEffect(() => {
    if (!mobileOpen) return;
    const prior = document.activeElement as HTMLElement | null;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { event.preventDefault(); setMobileOpen(false); mobileMenuButtonRef.current?.focus(); return; }
      if (event.key === 'Tab' && sidebarRef.current) {
        const items = sidebarRef.current.querySelectorAll<HTMLElement>('a[href],button:not([disabled]),select:not([disabled]),[tabindex="0"]');
        if (!items.length) return;
        const first = items[0]; const last = items[items.length - 1];
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener('keydown', onKey);
    document.body.style.overflow = 'hidden';
    window.setTimeout(() => sidebarRef.current?.querySelector<HTMLElement>('a[href],button:not([disabled]),select:not([disabled])')?.focus(), 0);
    return () => { document.removeEventListener('keydown', onKey); document.body.style.overflow = ''; if (prior && document.contains(prior)) prior.focus(); };
  }, [mobileOpen]);

  const departmentMatches = useMemo(() => {
    const q = query.trim();
    if (!q) return [];
    const dept = role === 'reception' ? null : 'orthopaedics';
    return state.patients
      .filter((p: Patient) => {
        const matchesDept = !dept || p.departments.includes(dept);
        return matchesDept && matchesPatient(p, q);
      })
      .slice(0, 5);
  }, [query, role, state.patients]);

  const submitSearch = (event: React.FormEvent) => {
    event.preventDefault();
    setSearchFocused(false);
    if (!query.trim()) {
      navigate(`${routeBase[role]}/patients`);
      return;
    }
    navigate(`${routeBase[role]}/patients?q=${encodeURIComponent(query.trim())}`);
  };

  const handleSelectPatient = (patientId: string) => {
    setSearchFocused(false);
    if (role === 'reception') {
      navigate(`/reception/patients?q=${encodeURIComponent(patientId)}`);
    } else {
      navigate(`${routeBase[role]}/consultation/${patientId}`);
    }
  };

  const signOut = () => {
    sessionStorage.clear();
    localStorage.removeItem('carehub-demo-role');
    logout();
  };

  return <div className={`app-shell${collapsed ? ' is-sidebar-collapsed' : ''}`}>
    <div className={`mobile-scrim${mobileOpen ? ' visible' : ''}`} onClick={() => setMobileOpen(false)} aria-hidden="true" />
    <aside ref={sidebarRef} id="primary-navigation" className={`sidebar portal-${role}${collapsed ? ' collapsed' : ''}${mobileOpen ? ' mobile-open' : ''}`} role={mobileOpen ? 'dialog' : undefined} aria-modal={mobileOpen || undefined} aria-label={`${info.label} navigation`}>
      <div className="sidebar-brand">
        <span className="brand-mark">
          <svg viewBox="0 0 36 36" fill="none" width="28" height="28" style={{ color: '#0EA5B0' }}>
            <circle cx="18" cy="18" r="17" stroke="currentColor" strokeWidth="2" />
            <ellipse cx="10" cy="18" rx="5" ry="3.5" fill="currentColor" opacity=".9" />
            <ellipse cx="26" cy="18" rx="5" ry="3.5" fill="currentColor" opacity=".9" />
            <rect x="10" y="15.5" width="16" height="5" rx="2.5" fill="currentColor" opacity=".7" />
          </svg>
        </span>
        <div className="brand-copy">
          <div className="brand-text">OrthoNova Clinic</div>
          <div className="brand-subtext">Precision Orthopaedics</div>
        </div>
      </div>
      <div className="sidebar-bg-art" aria-hidden="true">
        <img
          src={role === 'reception' ? '/images/sidebar-reception.webp' : '/images/sidebar-spine.webp'}
          alt=""
          className={`sidebar-bg-img${role === 'reception' ? ' is-reception' : ''}`}
        />
        <div className="sidebar-bg-overlay" />
      </div>
      <div className="sidebar-photo" aria-hidden="true">
        <img src="/images/clinic-sidebar.webp" alt="" />
        <div className="sidebar-photo-copy">
          <span>{role === 'reception' ? 'Today at OrthoNova Clinic' : 'Department workspace'}</span>
          <strong>
            {role === 'reception' ? 'Care, connected.' : info.label}
          </strong>
        </div>
      </div>
      <nav className="sidebar-nav" aria-label="Main menu"><div className="nav-section-label">Workspace</div>{links.map((item) => {
        const Icon = item.icon;
        return <NavLink key={item.to} to={item.to} end={item.to === `${routeBase[role]}/dashboard`} className={({ isActive }) => `nav-item${isActive || (item.to.endsWith('/consultation') && location.pathname.startsWith(`${item.to}/`)) ? ' active' : ''}`} title={collapsed ? item.label : undefined}>
          <Icon size={17} strokeWidth={1.9} /><span className="nav-label">{item.label}</span>
        </NavLink>;
      })}</nav>
      <div className="sidebar-footer"><div className="sidebar-profile"><span className="sidebar-avatar"><UserRound size={16} /></span><div className="sidebar-footer-text"><strong>{role === 'reception' ? 'Reception Portal' : 'Doctor Portal'}</strong><span>{role === 'orthopaedics' ? 'Orthopaedic department' : info.identity}</span></div><button type="button" className="icon-button sidebar-logout-btn" aria-label="Log out" title="Log out" onClick={signOut}><LogOut size={15} /></button></div></div>
    </aside>
    <div className="main-column">
      <header className="topbar">
        <div className="topbar-left">
          <button ref={mobileMenuButtonRef} className="icon-button mobile-menu-button" type="button" aria-label={mobileOpen ? 'Close navigation' : 'Open navigation'} aria-controls="primary-navigation" aria-expanded={mobileOpen} onClick={() => setMobileOpen((value) => !value)}>{mobileOpen ? <X size={19} /> : <Menu size={19} />}</button>
          <button className="icon-button desktop-collapse" type="button" aria-label={collapsed ? 'Expand navigation' : 'Collapse navigation'} onClick={() => setCollapsed((value) => !value)}>{collapsed ? <ChevronRight size={18} /> : <ChevronLeft size={18} />}</button>
          <div><div className="topbar-title">{title}</div><div className="topbar-date">{new Intl.DateTimeFormat('en-IN', { weekday: 'short', day: 'numeric', month: 'short' }).format(new Date())} · {info.label}</div></div>

          <div className="topbar-search-container" ref={searchContainerRef}>
            <form className="topbar-search" role="search" onSubmit={submitSearch}>
              <Search size={15} />
              <input
                aria-label="Search patients"
                placeholder="Find a patient"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                onFocus={() => setSearchFocused(true)}
              />
              {query && (
                <button
                  type="button"
                  style={{ background: 'transparent', border: 0, padding: 2, cursor: 'pointer', color: '#94A3B8' }}
                  onClick={() => { setQuery(''); navigate(`${routeBase[role]}/patients`); }}
                  aria-label="Clear patient search"
                >
                  <X size={13} />
                </button>
              )}
            </form>

            {searchFocused && query.trim().length > 0 && (
              <div className="topbar-search-dropdown" role="listbox">
                <div className="topbar-search-dropdown-header">
                  <span>Matching {role === 'orthopaedics' ? 'Ortho' : ''} Patients ({departmentMatches.length})</span>
                </div>
                {departmentMatches.length > 0 ? (
                  departmentMatches.map((pat: Patient) => (
                    <button
                      key={pat.id}
                      type="button"
                      className="topbar-search-result-item"
                      onClick={() => handleSelectPatient(pat.id)}
                    >
                      <div className="topbar-search-result-avatar">
                        {pat.fullName.split(' ').map((n: string) => n[0]).join('').slice(0, 2)}
                      </div>
                      <div className="topbar-search-result-info">
                        <strong>{pat.fullName}</strong>
                        <span>{pat.id} · {pat.gender} · {pat.phone}</span>
                      </div>
                      <span className="topbar-search-result-action">
                        {role === 'reception' ? 'View' : 'Consult'}
                      </span>
                    </button>
                  ))
                ) : (
                  <div className="topbar-search-empty">
                    No patients found matching "{query}"
                  </div>
                )}
                <div className="topbar-search-dropdown-footer">
                  <button type="button" onClick={submitSearch} className="topbar-search-all-link">
                    Press Enter to view all results in Patients directory &rarr;
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
        <div className="topbar-actions">
          <div
            className={`topbar-live-status status-${wsStatus}`}
            title={
              wsStatus === 'connected'
                ? 'WebSocket connected: Real-time updates active'
                : wsStatus === 'connecting'
                ? 'Connecting to real-time sync...'
                : 'Real-time updates disconnected'
            }
          >
            <span className="live-dot" />
            <span>{wsStatus === 'connected' ? 'Live' : wsStatus === 'connecting' ? 'Syncing' : 'Offline'}</span>
          </div>
          <div className="notification-wrap" ref={notificationWrapRef}>
            <button
              className="icon-button"
              type="button"
              aria-label={`Notifications (${unreadCount} unread)`}
              aria-expanded={showAlerts}
              onClick={() => setShowAlerts((value) => !value)}
              style={{ position: 'relative' }}
            >
              <Bell size={17} />
              {unreadCount > 0 && (
                <span className="notification-bell-badge">
                  {unreadCount > 9 ? '9+' : unreadCount}
                </span>
              )}
            </button>
            {showAlerts && (
              <div className="notification-popover" role="dialog" aria-label="Notifications and Reminders">
                <div className="notification-popover-header">
                  <div className="notification-header-title">
                    <Bell size={14} color="#0284C7" />
                    <span>Notifications & Reminders</span>
                    {unreadCount > 0 && <span className="notification-count-pill">{unreadCount}</span>}
                  </div>
                  <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                    {unreadCount > 0 && (
                      <button
                        type="button"
                        className="notification-mark-all-btn"
                        onClick={markAllAsRead}
                      >
                        Mark all as read
                      </button>
                    )}
                    {visibleNotifications.length > 0 && (
                      <button
                        type="button"
                        className="notification-mark-all-btn"
                        onClick={clearAllNotifications}
                      >
                        Clear all
                      </button>
                    )}
                  </div>
                </div>

                <div className="notification-tabs">
                  <button
                    type="button"
                    className={`notification-tab-btn ${activeNotifTab === 'all' ? 'active' : ''}`}
                    onClick={() => setActiveNotifTab('all')}
                  >
                    All ({visibleNotifications.length})
                  </button>
                  <button
                    type="button"
                    className={`notification-tab-btn ${activeNotifTab === 'reminder' ? 'active' : ''}`}
                    onClick={() => setActiveNotifTab('reminder')}
                  >
                    Reminders ({visibleNotifications.filter((n) => n.type === 'reminder').length})
                  </button>
                  <button
                    type="button"
                    className={`notification-tab-btn ${activeNotifTab === 'queue' ? 'active' : ''}`}
                    onClick={() => setActiveNotifTab('queue')}
                  >
                    Queue ({visibleNotifications.filter((n) => n.type === 'queue').length})
                  </button>
                </div>

                <div className="notification-list">
                  {filteredNotifs.length > 0 ? (
                    filteredNotifs.map((item) => {
                      const isUnread = !readKeys.has(item.id);
                      return (
                        <div
                          key={item.id}
                          className={`notification-item ${isUnread ? 'unread' : ''}`}
                          onClick={() => {
                            if (isUnread) markAsRead([item.id]);
                            setShowAlerts(false);
                            navigate(item.path);
                          }}
                        >
                          <div className={`notification-icon-wrap ${item.type}`}>
                            {item.type === 'reminder' ? (
                              <CalendarClock size={15} />
                            ) : (
                              <Clock3 size={15} />
                            )}
                          </div>
                          <div className="notification-body">
                            <p className="notification-item-title">{item.title}</p>
                            <p className="notification-item-sub">{item.subtitle}</p>
                          </div>
                          <div className="notification-side-actions">
                            {item.type === 'reminder' && item.phone && (
                              <button
                                type="button"
                                className="notification-wa-btn"
                                title="Send WhatsApp reminder"
                                onClick={(e) => handleQuickWhatsApp(e, item)}
                              >
                                <WhatsAppIcon size={11} /> WA
                              </button>
                            )}
                            {isUnread && (
                              <button
                                type="button"
                                className="notification-dismiss-btn"
                                title="Mark as read"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  markAsRead([item.id]);
                                }}
                              >
                                <Check size={12} />
                              </button>
                            )}
                            <button
                              type="button"
                              className="notification-dismiss-btn"
                              title="Dismiss"
                              onClick={(e) => {
                                e.stopPropagation();
                                dismissNotification(item.id);
                              }}
                            >
                              <X size={12} />
                            </button>
                          </div>
                        </div>
                      );
                    })
                  ) : (
                    <div className="notification-empty">
                      <CheckCheck size={28} color="#10B981" />
                      <strong>You're all caught up</strong>
                      <span>No pending reminders or active queue alerts.</span>
                    </div>
                  )}
                </div>

                <div className="notification-popover-footer">
                  <span
                    className="notification-footer-link"
                    onClick={() => {
                      setShowAlerts(false);
                      navigate(role === 'reception' ? '/reception/follow-ups' : '/ortho/follow-ups');
                    }}
                  >
                    View all follow-up reminders &rarr;
                  </span>
                  <span
                    className="notification-footer-link"
                    onClick={() => {
                      setShowAlerts(false);
                      navigate(role === 'reception' ? '/reception/queue' : '/ortho/consultation');
                    }}
                  >
                    Live queue &rarr;
                  </span>
                </div>
              </div>
            )}
          </div>
          <div
            className="topbar-user"
            title={role === 'reception' ? 'Reception Portal' : 'Doctor Portal'}
            style={{ cursor: 'default', userSelect: 'none' }}
          >
            <span className="avatar small teal">{role === 'reception' ? 'RP' : 'DP'}</span>
            <div className="topbar-user-copy">
              <strong>{role === 'reception' ? 'Reception Portal' : 'Doctor Portal'}</strong>
              <span style={{ color: '#64748B', fontSize: '11px', fontWeight: 500 }}>
                {role === 'reception' ? 'Front Desk' : 'Orthopaedics'}
              </span>
            </div>
          </div>
          <button className="icon-button topbar-logout-btn" type="button" aria-label="Log out" title="Log out" onClick={signOut}>
            <LogOut size={16} />
          </button>
        </div>
      </header>
      <main className="page-content">
        <div key={location.pathname} className="page-transition-wrap">
          <Outlet />
        </div>
      </main>
    </div>
  </div>;
}
