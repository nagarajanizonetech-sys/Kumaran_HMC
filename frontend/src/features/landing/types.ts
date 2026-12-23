import type React from "react";

export type RouteNavigate = (path: string) => void;

export interface ClinicalService {
  id: string;
  category: string;
  specialty: string;
  badge: string;
  title: string;
  doctor: string;
  summary: string;
  highlights: string[];
  url?: string;
  [key: string]: any;
}

export interface Service3DItem {
  key: string;
  badge: string;
  title: string;
  subtitle: string;
  image: string;
  accentGlow: string;
  accentBorder: string;
  badgeBg: string;
  badgeColor: string;
  badgeBorder: string;
  highlights: string[];
  [key: string]: any;
}

export interface OrbitalReviewItem {
  name: string;
  role: string;
  initials: string;
  color: string;
  stars: number;
  quote: string;
  [key: string]: any;
}

export interface StreamReviewItem {
  name: string;
  care: string;
  initials: string;
  quote: string;
  location: string;
  [key: string]: any;
}

export interface HomeTestimonialItem {
  id: string;
  name: string;
  quote: string;
  author?: string;
  role: string;
  theme: string;
  highlight: string;
  initials: string;
  location: string;
  dept: string;
  rating: number;
  [key: string]: any;
}

export interface EnquiryFormState {
  name: string;
  phone: string;
  specialty: string;
  message: string;
}

export interface LandingPageProps {
  loginTarget?: string;
  onLogin?: (e?: React.MouseEvent) => void;
  onSubmitEnquiry?: (form: EnquiryFormState) => void;
}

export interface SiteHeaderProps {
  menu: boolean;
  setMenu: (menu: boolean) => void;
  route: string;
  navigate: RouteNavigate;
  loginTarget?: string;
  onLogin?: (e?: React.MouseEvent) => void;
}

export interface AnimatedHeroTitleProps {
  line1: string;
  line2: string;
  className?: string;
  style?: React.CSSProperties;
  title?: string;
  [key: string]: any;
}

export interface IconProps {
  n: string;
  s?: number;
  c?: string;
  [key: string]: any;
}

export interface LogoProps {
  light?: boolean;
  onClick?: (e: React.MouseEvent<HTMLAnchorElement>) => void;
  [key: string]: any;
}

export interface RevealProps {
  children: React.ReactNode;
  delay?: number;
  className?: string;
  [key: string]: any;
}
