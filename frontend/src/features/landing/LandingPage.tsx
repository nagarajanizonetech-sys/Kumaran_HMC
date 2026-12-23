import React, { useEffect, useRef, useState } from 'react';
import { motion, useInView } from 'framer-motion';
import {
  Activity,
  ArrowRight,
  Award,
  Bone,
  Calendar,
  CheckCircle2,
  Clock,
  Droplets,
  ExternalLink,
  HeartPulse,
  Layers,
  LogIn,
  Mail,
  MapPin,
  Menu,
  Microscope,
  Phone,
  ScanLine,
  ShieldCheck,
  ShieldPlus,
  Stethoscope,
  X,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { OrthoNovaLogo } from '../../components/shared/OrthoNovaLogo';
import { requestJson } from '../../services/api/httpClient';
import { DATA_MODE } from '../../services/repositories/mode';
import './landing.css';

// ─── Clinic Data (Reusing existing OrthoNova clinic info) ─────────────────────
const CLINIC = {
  name: 'OrthoNova Orthopaedic Clinic',
  phone: '+91 9876543210',
  email: 'info@orthonova.in',
  address: '1st Cross Street, West Thillai Nagar, Tennur, Tiruchirappalli, Tamil Nadu 620018',
  hoursPrimary: 'Monday – Saturday: 8:30 AM – 8:30 PM',
  hoursSecondary: 'Sunday: On-Call Emergency Care',
  mapUrl:
    'https://www.google.com/maps/search/?api=1&query=1st+Cross+Street+West+Thillai+Nagar+Tennur+Tiruchirappalli+Tamil+Nadu+620018',
};

const NAV_ITEMS = [
  { id: 'home', label: 'Home' },
  { id: 'about', label: 'About' },
  { id: 'services', label: 'Services' },
  { id: 'contact', label: 'Contact' },
];

const HERO_STATS = [
  { target: 5000, suffix: '+', label: 'Surgeries Performed' },
  { target: 98, suffix: '%', label: 'Patient Satisfaction' },
  { target: 15, suffix: '+', label: 'Years Experience' },
];

const SERVICES = [
  {
    title: 'Joint Replacement',
    desc: 'Precision total and partial knee and hip arthroplasty designed for durable implant alignment and rapid recovery.',
    icon: Bone,
  },
  {
    title: 'Arthroscopy',
    desc: 'Minimally invasive keyhole surgery for ligament reconstruction, meniscus repair, and shoulder stabilization.',
    icon: ScanLine,
  },
  {
    title: 'Sports Injury Treatment',
    desc: 'Comprehensive evaluation and targeted repair for ACL/PCL tears, tendon injuries, and safe return to sport.',
    icon: Activity,
  },
  {
    title: 'Spine Care',
    desc: 'Evidence-based management for disc prolapse, sciatica, cervical spondylosis, and postural back pain.',
    icon: Layers,
  },
  {
    title: 'Fracture Management',
    desc: 'Prompt anatomical reduction, internal fixation, and structured follow-up for complex bone and joint trauma.',
    icon: ShieldPlus,
  },
  {
    title: 'Physiotherapy & Rehabilitation',
    desc: 'Guided post-operative mobilization, strength conditioning, and tailored joint mobility protocols.',
    icon: HeartPulse,
  },
  {
    title: 'Regenerative PRP Therapy',
    desc: 'Autologous platelet-rich plasma day-care therapy to support natural cartilage and tendon healing.',
    icon: Droplets,
  },
];

const ABOUT_FEATURES = [
  {
    title: 'Precision Diagnostics',
    desc: 'Digital musculoskeletal assessment & imaging.',
    icon: Microscope,
  },
  {
    title: 'Minimally Invasive',
    desc: 'Tissue-sparing keyhole surgical techniques.',
    icon: ShieldCheck,
  },
  {
    title: 'Guided Rehabilitation',
    desc: 'Tailored mobility & physiotherapy recovery.',
    icon: HeartPulse,
  },
  {
    title: 'Patient-First Care',
    desc: 'Transparent plans built around your comfort.',
    icon: Stethoscope,
  },
];

function scrollToSection(id: string) {
  const el = document.getElementById(id);
  if (!el) return;
  const offset = 74;
  const top = el.getBoundingClientRect().top + window.scrollY - offset;
  window.scrollTo({ top, behavior: 'smooth' });
}

// ─── Animated Counter ─────────────────────────────────────────────────────────
const AnimatedCounter: React.FC<{ target: number; suffix: string }> = ({ target, suffix }) => {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true, amount: 0.4 });
  const [count, setCount] = useState(0);

  useEffect(() => {
    if (!inView) return;
    let frameId = 0;
    const duration = 1200;
    const start = performance.now();

    const step = (now: number) => {
      const progress = Math.min((now - start) / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      setCount(Math.round(eased * target));
      if (progress < 1) {
        frameId = requestAnimationFrame(step);
      }
    };

    frameId = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frameId);
  }, [inView, target]);

  return (
    <span ref={ref}>
      {count}
      {suffix}
    </span>
  );
};

// ─── Header / Navigation ──────────────────────────────────────────────────────
const HeaderNav: React.FC<{ activeSection: string; onLogin: () => void }> = ({
  activeSection,
  onLogin,
}) => {
  const [scrolled, setScrolled] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 24);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  const handleNav = (id: string) => {
    setMobileOpen(false);
    scrollToSection(id);
  };

  return (
    <>
      <header className={`on-header${scrolled ? ' scrolled' : ''}`}>
        <div className="on-container on-header-inner">
          <button
            type="button"
            className="on-logo-btn"
            onClick={() => handleNav('home')}
            aria-label="OrthoNova Orthopaedic Clinic Home"
          >
            <OrthoNovaLogo subtitle="Orthopaedic Clinic" size="md" />
          </button>

          <nav className="on-nav" aria-label="Primary navigation">
            {NAV_ITEMS.map((item) => (
              <button
                key={item.id}
                type="button"
                className={`on-nav-link${activeSection === item.id ? ' active' : ''}`}
                onClick={() => handleNav(item.id)}
              >
                {item.label}
              </button>
            ))}
          </nav>

          <div className="on-header-actions">
            <button type="button" className="on-staff-btn" onClick={onLogin}>
              <LogIn size={15} />
              <span>Staff Login</span>
            </button>
            <button
              type="button"
              className="on-btn-primary on-nav-cta"
              onClick={() => handleNav('contact')}
            >
              <Calendar size={15} />
              <span>Book Appointment</span>
            </button>
          </div>

          <button
            type="button"
            className="on-hamburger"
            aria-label={mobileOpen ? 'Close navigation menu' : 'Open navigation menu'}
            aria-expanded={mobileOpen}
            onClick={() => setMobileOpen((prev) => !prev)}
          >
            {mobileOpen ? <X size={20} /> : <Menu size={20} />}
          </button>
        </div>
      </header>

      {mobileOpen && (
        <motion.div
          className="on-mobile-drawer"
          initial={{ opacity: 0, y: -10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.2 }}
        >
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`on-mobile-link${activeSection === item.id ? ' active' : ''}`}
              onClick={() => handleNav(item.id)}
            >
              {item.label}
            </button>
          ))}
          <div className="on-mobile-actions">
            <button
              type="button"
              className="on-staff-btn"
              style={{ justifyContent: 'center' }}
              onClick={() => {
                setMobileOpen(false);
                onLogin();
              }}
            >
              <LogIn size={15} />
              <span>Staff Login</span>
            </button>
            <button
              type="button"
              className="on-btn-primary"
              style={{ padding: '10px 14px', fontSize: '13.5px' }}
              onClick={() => handleNav('contact')}
            >
              <span>Book Appointment</span>
            </button>
          </div>
        </motion.div>
      )}
    </>
  );
};

// ─── Hero Section ─────────────────────────────────────────────────────────────
const HeroSection: React.FC = () => (
  <section id="home" className="on-hero">
    <div className="on-hero-bg" aria-hidden="true">
      <img
        src="/assets/hero-orthopaedics.jpg"
        alt="Modern OrthoNova orthopaedic rehabilitation and consultation suite"
        className="on-hero-img"
      />
      <div className="on-hero-overlay" />
      <div className="on-hero-bottom-fade" />
    </div>

    <div className="on-container">
      <div className="on-hero-content">
        <motion.div
          className="on-hero-badge"
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5 }}
        >
          <span className="on-badge-pulse" />
          <span>SPECIALIST ORTHOPAEDIC CARE</span>
        </motion.div>

        <motion.h1
          className="on-hero-title"
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55, delay: 0.1 }}
        >
          Move Better.
          <br />
          Live <span className="on-hero-title-accent">Without Limits.</span>
        </motion.h1>

        <motion.p
          className="on-hero-desc"
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55, delay: 0.18 }}
        >
          Advanced orthopaedic care, joint replacement, arthroscopy and regenerative treatments
          designed to help you return to a healthier and more active life.
        </motion.p>

        <motion.div
          className="on-hero-ctas"
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55, delay: 0.26 }}
        >
          <button
            type="button"
            className="on-btn-primary"
            onClick={() => scrollToSection('contact')}
          >
            <Calendar size={17} />
            <span>Book Appointment</span>
          </button>
          <button
            type="button"
            className="on-btn-secondary"
            onClick={() => scrollToSection('services')}
          >
            <span>Explore Services</span>
            <ArrowRight size={16} />
          </button>
        </motion.div>

        <motion.div
          className="on-hero-stats"
          initial={{ opacity: 0, y: 22 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, delay: 0.34 }}
        >
          {HERO_STATS.map((stat) => (
            <div key={stat.label} className="on-stat-card">
              <strong className="on-stat-value">
                <AnimatedCounter target={stat.target} suffix={stat.suffix} />
              </strong>
              <span className="on-stat-label">{stat.label}</span>
            </div>
          ))}
        </motion.div>
      </div>
    </div>
  </section>
);

// ─── About Section ────────────────────────────────────────────────────────────
const AboutSection: React.FC = () => (
  <section id="about" className="on-section on-section-white">
    <div className="on-container">
      <div className="on-about-grid">
        <motion.div
          className="on-about-media"
          initial={{ opacity: 0, x: -24 }}
          whileInView={{ opacity: 1, x: 0 }}
          viewport={{ once: true, amount: 0.25 }}
          transition={{ duration: 0.6 }}
        >
          <div className="on-about-img-frame">
            <img
              src="/assets/about-clinic.jpg"
              alt="OrthoNova Orthopaedic Clinic diagnostic review and rehabilitation room"
              loading="lazy"
            />
          </div>
          <div className="on-about-float-card">
            <div className="on-about-float-icon">
              <Award size={20} />
            </div>
            <div>
              <strong>Trusted Orthopaedic Care</strong>
              <span>Evidence-based surgical &amp; non-surgical pathways</span>
            </div>
          </div>
        </motion.div>

        <motion.div
          className="on-about-copy"
          initial={{ opacity: 0, x: 24 }}
          whileInView={{ opacity: 1, x: 0 }}
          viewport={{ once: true, amount: 0.25 }}
          transition={{ duration: 0.6 }}
        >
          <div className="on-eyebrow">About OrthoNova</div>
          <h2 className="on-section-title">
            Restoring Natural Movement with{' '}
            <span className="on-gradient-text">Clinical Precision</span>
          </h2>
          <p>
            OrthoNova Orthopaedic Clinic delivers dedicated musculoskeletal care in Tiruchirappalli,
            combining modern surgical protocols, minimally invasive joint preservation, and structured
            rehabilitation.
          </p>
          <p>
            Every consultation focuses on accurate diagnosis, clear guidance, and personalized
            treatment plans built around your anatomy and long-term mobility goals.
          </p>

          <div className="on-about-features">
            {ABOUT_FEATURES.map((item) => {
              const IconComp = item.icon;
              return (
                <div key={item.title} className="on-about-feature">
                  <div className="on-about-feature-icon">
                    <IconComp size={17} />
                  </div>
                  <div>
                    <strong>{item.title}</strong>
                    <span>{item.desc}</span>
                  </div>
                </div>
              );
            })}
          </div>

          <button
            type="button"
            className="on-btn-primary"
            onClick={() => scrollToSection('services')}
          >
            <span>Explore Clinical Services</span>
            <ArrowRight size={16} />
          </button>
        </motion.div>
      </div>
    </div>
  </section>
);

// ─── Services Section ─────────────────────────────────────────────────────────
const ServicesSection: React.FC = () => (
  <section id="services" className="on-section on-section-light">
    <div className="on-container">
      <motion.div
        className="on-section-header"
        initial={{ opacity: 0, y: 20 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, amount: 0.25 }}
        transition={{ duration: 0.5 }}
      >
        <div className="on-eyebrow">Our Services</div>
        <h2 className="on-section-title">
          Comprehensive <span className="on-gradient-text">Orthopaedic</span> Treatments
        </h2>
        <p className="on-section-sub">
          Focused care across joint reconstruction, sports injuries, spine health, trauma management,
          and regenerative therapies.
        </p>
      </motion.div>

      <div className="on-services-grid">
        {SERVICES.map((service, index) => {
          const ServiceIcon = service.icon;
          return (
            <motion.article
              key={service.title}
              className="on-service-card"
              initial={{ opacity: 0, y: 24 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.15 }}
              transition={{ duration: 0.45, delay: index * 0.05 }}
            >
              <div className="on-service-icon-box">
                <ServiceIcon size={24} strokeWidth={2} />
              </div>
              <h3 className="on-service-title">{service.title}</h3>
              <p className="on-service-desc">{service.desc}</p>
              <button
                type="button"
                className="on-service-action"
                onClick={() => scrollToSection('contact')}
              >
                <span>Enquire now</span>
                <ArrowRight size={14} />
              </button>
            </motion.article>
          );
        })}
      </div>
    </div>
  </section>
);

// ─── Contact Section ──────────────────────────────────────────────────────────
const ContactSection: React.FC = () => {
  const [form, setForm] = useState({ name: '', phone: '', concern: '', message: '', website: '' });
  const [sent, setSent] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.name.trim() || !form.phone.trim()) return;
    setSubmitError(null);
    if (DATA_MODE === 'api') {
      setSubmitting(true);
      try {
        await requestJson('/public/enquiries', {
          method: 'POST',
          body: JSON.stringify({
            name: form.name.trim(),
            phone: form.phone.trim(),
            concern: form.concern || undefined,
            message: form.message.trim() || undefined,
            website: form.website || undefined,
          }),
        });
        setSent(true);
      } catch (err) {
        setSubmitError(err instanceof Error ? err.message : 'Could not submit enquiry. Please try again.');
      } finally {
        setSubmitting(false);
      }
    } else {
      setSent(true);
    }
  };

  return (
    <section id="contact" className="on-section on-section-white">
      <div className="on-container">
        <div className="on-contact-grid">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.25 }}
            transition={{ duration: 0.5 }}
          >
            <div className="on-eyebrow">Contact Us</div>
            <h2 className="on-section-title">
              Start Your <span className="on-gradient-text">Recovery</span> Journey
            </h2>
            <p className="on-section-sub">
              Reach out to schedule an orthopaedic consultation or speak directly with our clinic
              reception desk.
            </p>

            <div className="on-contact-cards">
              <div className="on-contact-card">
                <div className="on-contact-icon">
                  <MapPin size={19} />
                </div>
                <div>
                  <strong>Clinic Address</strong>
                  <span>{CLINIC.address}</span>
                  <a
                    href={CLINIC.mapUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="on-map-link"
                  >
                    <span>View on Google Maps</span>
                    <ExternalLink size={12} />
                  </a>
                </div>
              </div>

              <div className="on-contact-card">
                <div className="on-contact-icon">
                  <Phone size={19} />
                </div>
                <div>
                  <strong>Phone Number</strong>
                  <a href={`tel:${CLINIC.phone.replace(/\s+/g, '')}`}>{CLINIC.phone}</a>
                </div>
              </div>

              <div className="on-contact-card">
                <div className="on-contact-icon">
                  <Mail size={19} />
                </div>
                <div>
                  <strong>Email Address</strong>
                  <a href={`mailto:${CLINIC.email}`}>{CLINIC.email}</a>
                </div>
              </div>

              <div className="on-contact-card">
                <div className="on-contact-icon">
                  <Clock size={19} />
                </div>
                <div>
                  <strong>Working Hours</strong>
                  <span>{CLINIC.hoursPrimary}</span>
                  <span style={{ color: '#718096', fontSize: '13px', fontWeight: 500 }}>
                    {CLINIC.hoursSecondary}
                  </span>
                </div>
              </div>
            </div>
          </motion.div>

          <motion.div
            className="on-form-card"
            initial={{ opacity: 0, y: 24 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.2 }}
            transition={{ duration: 0.55 }}
          >
            {sent ? (
              <div className="on-form-success">
                <div className="on-success-badge">
                  <CheckCircle2 size={30} />
                </div>
                <h3>Appointment Request Received</h3>
                <p>
                  Thank you, <strong>{form.name}</strong>. Our reception team will reach out to{' '}
                  <strong>{form.phone}</strong> shortly to confirm your consultation slot.
                </p>
                <button
                  type="button"
                  className="on-btn-primary"
                  onClick={() => {
                    setSent(false);
                    setForm({ name: '', phone: '', concern: '', message: '', website: '' });
                  }}
                >
                  Submit Another Enquiry
                </button>
              </div>
            ) : (
              <form onSubmit={handleSubmit}>
                <h3 className="on-form-title">Book an Appointment</h3>
                <p className="on-form-sub">
                  Share your contact details and our care coordinator will confirm your visit.
                </p>

                <div className="on-form-grid-2">
                  <div className="on-field">
                    <label htmlFor="contact-name">Full Name *</label>
                    <input
                      id="contact-name"
                      type="text"
                      placeholder="Enter your name"
                      value={form.name}
                      onChange={(e) => setForm({ ...form, name: e.target.value })}
                      required
                    />
                  </div>
                  <div className="on-field">
                    <label htmlFor="contact-phone">Mobile Number *</label>
                    <input
                      id="contact-phone"
                      type="tel"
                      placeholder="+91 XXXXX XXXXX"
                      value={form.phone}
                      onChange={(e) => setForm({ ...form, phone: e.target.value })}
                      required
                    />
                  </div>
                </div>

                <div className="on-field">
                  <label htmlFor="contact-concern">Orthopaedic Service</label>
                  <select
                    id="contact-concern"
                    value={form.concern}
                    onChange={(e) => setForm({ ...form, concern: e.target.value })}
                  >
                    <option value="">Select a service or concern</option>
                    <option>Joint Replacement</option>
                    <option>Arthroscopy</option>
                    <option>Sports Injury Treatment</option>
                    <option>Spine Care</option>
                    <option>Fracture Management</option>
                    <option>Physiotherapy &amp; Rehabilitation</option>
                    <option>Regenerative PRP Therapy</option>
                    <option>General Orthopaedic Consultation</option>
                  </select>
                </div>

                <div className="on-field">
                  <label htmlFor="contact-message">Symptoms / Preferred Date</label>
                  <textarea
                    id="contact-message"
                    rows={4}
                    placeholder="Briefly describe your joint or mobility concern..."
                    value={form.message}
                    onChange={(e) => setForm({ ...form, message: e.target.value })}
                  />
                </div>

                <div className="on-field" style={{ display: 'none' }} aria-hidden="true">
                  <label htmlFor="contact-website">Website</label>
                  <input
                    id="contact-website"
                    type="text"
                    tabIndex={-1}
                    autoComplete="off"
                    value={form.website}
                    onChange={(e) => setForm({ ...form, website: e.target.value })}
                  />
                </div>

                {submitError && (
                  <p style={{ color: '#DC2626', fontSize: '13px', marginBottom: '10px' }}>{submitError}</p>
                )}

                <button
                  type="submit"
                  className="on-btn-primary"
                  disabled={submitting}
                  style={{ width: '100%', padding: '14px 24px' }}
                >
                  <span>{submitting ? 'Submitting...' : 'Request Appointment'}</span>
                  <ArrowRight size={16} />
                </button>
                <p className="on-form-note">
                  Reception desk responds promptly during clinic hours to confirm your token.
                </p>
              </form>
            )}
          </motion.div>
        </div>
      </div>
    </section>
  );
};

// ─── Footer ───────────────────────────────────────────────────────────────────
const SiteFooter: React.FC<{ onLogin: () => void }> = ({ onLogin }) => (
  <footer className="on-footer">
    <div className="on-container">
      <div className="on-footer-grid">
        <div>
          <OrthoNovaLogo subtitle="Orthopaedic Clinic" size="md" />
          <p className="on-footer-desc">
            Precision orthopaedic care, minimally invasive surgery, and structured rehabilitation
            focused on restoring confident movement.
          </p>
          <div className="on-social-row" aria-label="Social channels">
            <a
              href={CLINIC.mapUrl}
              target="_blank"
              rel="noreferrer"
              className="on-social-btn"
              aria-label="Clinic Location Map"
              title="Find us on Google Maps"
            >
              <MapPin size={16} />
            </a>
            <a
              href={`tel:${CLINIC.phone.replace(/\s+/g, '')}`}
              className="on-social-btn"
              aria-label="Call OrthoNova Clinic"
              title="Call OrthoNova Clinic"
            >
              <Phone size={16} />
            </a>
            <a
              href={`mailto:${CLINIC.email}`}
              className="on-social-btn"
              aria-label="Email OrthoNova Clinic"
              title="Email OrthoNova Clinic"
            >
              <Mail size={16} />
            </a>
          </div>
        </div>

        <div>
          <strong className="on-footer-heading">Quick Links</strong>
          <div className="on-footer-links">
            {NAV_ITEMS.map((item) => (
              <button
                key={item.id}
                type="button"
                className="on-footer-link"
                onClick={() => scrollToSection(item.id)}
              >
                {item.label}
              </button>
            ))}
            <button type="button" className="on-footer-link" onClick={onLogin}>
              Staff Portal Login
            </button>
          </div>
        </div>

        <div>
          <strong className="on-footer-heading">Core Services</strong>
          <div className="on-footer-links">
            {SERVICES.slice(0, 5).map((service) => (
              <button
                key={service.title}
                type="button"
                className="on-footer-link"
                onClick={() => scrollToSection('services')}
              >
                {service.title}
              </button>
            ))}
          </div>
        </div>

        <div>
          <strong className="on-footer-heading">Clinic Contact</strong>
          <div className="on-footer-contact-list">
            <div className="on-footer-contact-item">
              <Phone size={15} />
              <a href={`tel:${CLINIC.phone.replace(/\s+/g, '')}`}>{CLINIC.phone}</a>
            </div>
            <div className="on-footer-contact-item">
              <Mail size={15} />
              <a href={`mailto:${CLINIC.email}`}>{CLINIC.email}</a>
            </div>
            <div className="on-footer-contact-item">
              <MapPin size={15} />
              <span>{CLINIC.address}</span>
            </div>
            <div className="on-footer-contact-item">
              <Clock size={15} />
              <span>{CLINIC.hoursPrimary}</span>
            </div>
          </div>
        </div>
      </div>

      <div className="on-footer-bottom">
        <span>
          &copy; {new Date().getFullYear()} OrthoNova Orthopaedic Clinic. All rights reserved.
        </span>
        <span>Tiruchirappalli, Tamil Nadu · Specialist Orthopaedic Care</span>
      </div>
    </div>
  </footer>
);

// ─── Main Landing Page ────────────────────────────────────────────────────────
export const LandingPage: React.FC<{
  loginTarget?: string;
  onLogin?: (e?: React.MouseEvent) => void;
}> = ({ loginTarget = '/login', onLogin }) => {
  const navigate = useNavigate();
  const [activeSection, setActiveSection] = useState('home');

  useEffect(() => {
    document.title = 'OrthoNova | Orthopaedic Clinic';
  }, []);

  useEffect(() => {
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting && entry.intersectionRatio >= 0.3) {
            setActiveSection(entry.target.id);
          }
        });
      },
      { threshold: [0.3, 0.6] }
    );

    NAV_ITEMS.forEach((item) => {
      const el = document.getElementById(item.id);
      if (el) observer.observe(el);
    });

    return () => observer.disconnect();
  }, []);

  const goToLogin = () => {
    if (onLogin) onLogin();
    else navigate(loginTarget);
  };

  return (
    <div className="on-landing">
      <HeaderNav activeSection={activeSection} onLogin={goToLogin} />
      <main>
        <HeroSection />
        <AboutSection />
        <ServicesSection />
        <ContactSection />
      </main>
      <SiteFooter onLogin={goToLogin} />
    </div>
  );
};

export default LandingPage;
