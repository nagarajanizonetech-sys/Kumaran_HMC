import React from 'react';

interface OrthoNovaLogoProps {
  subtitle?: string;
  size?: 'sm' | 'md' | 'lg';
  className?: string;
}

export const OrthoNovaLogo: React.FC<OrthoNovaLogoProps> = ({
  subtitle = 'Orthopaedic Clinic',
  size = 'md',
  className = '',
}) => {
  const iconSize = size === 'sm' ? 34 : size === 'lg' ? 44 : 38;
  const titleSize = size === 'sm' ? '16px' : size === 'lg' ? '22px' : '19px';
  const subSize = size === 'sm' ? '10.5px' : size === 'lg' ? '12px' : '11px';

  return (
    <span
      className={`on-brand-lockup ${className}`}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: size === 'sm' ? '10px' : '12px',
        textAlign: 'left',
        userSelect: 'none',
      }}
    >
      <span
        style={{
          width: iconSize,
          height: iconSize,
          borderRadius: size === 'lg' ? '12px' : '10px',
          background: 'linear-gradient(135deg, #3B82C4 0%, #20B8A8 100%)',
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          boxShadow: '0 6px 16px rgba(59, 130, 196, 0.24)',
          flexShrink: 0,
        }}
      >
        <svg
          width={Math.round(iconSize * 0.6)}
          height={Math.round(iconSize * 0.6)}
          viewBox="0 0 32 32"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          aria-hidden="true"
        >
          <path
            d="M14 5h4v9h9v4h-9v9h-4v-9H5v-4h9V5z"
            fill="#FFFFFF"
            fillOpacity="0.96"
          />
          <circle cx="16" cy="16" r="2.2" fill="#20B8A8" />
        </svg>
      </span>
      <span style={{ display: 'flex', flexDirection: 'column', lineHeight: 1.15 }}>
        <strong
          style={{
            fontSize: titleSize,
            fontWeight: 800,
            letterSpacing: '-0.025em',
            color: '#243447',
          }}
        >
          Ortho<span style={{ color: '#3B82C4' }}>Nova</span>
        </strong>
        {subtitle && (
          <small
            style={{
              fontSize: subSize,
              fontWeight: 600,
              color: '#718096',
              letterSpacing: '0.02em',
              marginTop: '2px',
            }}
          >
            {subtitle}
          </small>
        )}
      </span>
    </span>
  );
};
