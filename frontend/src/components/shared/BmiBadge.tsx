import { Badge } from '../ui/Badge';
import {
  BMI_CHILD_NOTE,
  BMI_TOOLTIP_TEXT,
  formatBmiValue,
  type BmiCategoryInfo,
} from '../../utils/bmi';

interface BmiBadgeProps {
  bmi: number | null;
  category: BmiCategoryInfo | null;
  ageYears?: number | null;
  compact?: boolean;
  showChildNote?: boolean;
}

export function BmiBadge({
  bmi,
  category,
  ageYears,
  compact = false,
  showChildNote = true,
}: BmiBadgeProps) {
  const valueText = formatBmiValue(bmi);
  const hasValue = bmi !== null && Number.isFinite(bmi) && bmi > 0;
  const isChildOrUnknownAge = ageYears === null || ageYears === undefined || ageYears < 18;
  const ariaLabel = hasValue
    ? category
      ? `BMI ${valueText}, ${category.label}`
      : `BMI ${valueText}`
    : 'BMI not calculated';

  if (!hasValue) {
    return (
      <span aria-label={ariaLabel} style={{ color: 'var(--muted)', fontWeight: 600 }}>
        --
      </span>
    );
  }

  return (
    <span
      aria-label={ariaLabel}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: compact ? '5px' : '6px',
        flexWrap: 'wrap',
        maxWidth: '100%',
      }}
    >
      <strong style={{ color: 'var(--navy)' }}>
        {valueText}
        {!compact && <span style={{ fontWeight: 500, fontSize: '0.88em', color: 'var(--muted)' }}> kg/m²</span>}
      </strong>
      {category ? (
        <span title={BMI_TOOLTIP_TEXT} style={{ display: 'inline-flex' }}>
          <Badge tone={category.tone}>{category.label}</Badge>
        </span>
      ) : (
        showChildNote &&
        isChildOrUnknownAge && (
          <span
            style={{
              fontSize: '10.5px',
              lineHeight: 1.3,
              color: 'var(--muted)',
              fontWeight: 500,
            }}
          >
            {BMI_CHILD_NOTE}
          </span>
        )
      )}
    </span>
  );
}

interface BmiReadOnlyFieldProps {
  id: string;
  bmi: number | null;
  category: BmiCategoryInfo | null;
  ageYears?: number | null;
  compact?: boolean;
}

export function BmiReadOnlyField({
  id,
  bmi,
  category,
  ageYears,
  compact = false,
}: BmiReadOnlyFieldProps) {
  const valueText = formatBmiValue(bmi);
  const hasValue = bmi !== null && Number.isFinite(bmi) && bmi > 0;
  const isChildOrUnknownAge = ageYears === null || ageYears === undefined || ageYears < 18;
  const ariaLabel = hasValue
    ? category
      ? `BMI ${valueText}, ${category.label}`
      : `BMI ${valueText}`
    : 'BMI not calculated';

  return (
    <div className="field" style={{ minWidth: 0 }}>
      <label
        htmlFor={id}
        style={
          compact
            ? { fontSize: '10px', color: 'var(--muted)', display: 'flex', justifyContent: 'space-between', gap: '4px', marginBottom: '2px', flexWrap: 'wrap' }
            : { display: 'flex', justifyContent: 'space-between', gap: '6px', flexWrap: 'wrap', alignItems: 'center' }
        }
      >
        <span>BMI (kg/m²)</span>
        <span style={{ fontSize: compact ? '9px' : '10.5px', color: 'var(--muted)', fontWeight: 500 }}>
          Auto-calculated
        </span>
      </label>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: '6px',
          flexWrap: 'wrap',
          minHeight: compact ? '28px' : '38px',
          padding: compact ? '3px 6px' : '6px 10px',
          borderRadius: '8px',
          border: '1px solid var(--line)',
          background: '#F8FAFC',
        }}
      >
        <input
          id={id}
          type="text"
          readOnly
          tabIndex={-1}
          aria-readonly="true"
          aria-label={ariaLabel}
          value={valueText}
          style={{
            border: 0,
            background: 'transparent',
            padding: 0,
            width: compact ? '38px' : '44px',
            fontWeight: 700,
            fontSize: compact ? '11.5px' : '13px',
            color: hasValue ? 'var(--navy)' : 'var(--muted)',
            pointerEvents: 'none',
            outline: 'none',
          }}
        />
        {hasValue && category && (
          <span title={BMI_TOOLTIP_TEXT} style={{ display: 'inline-flex' }}>
            <Badge tone={category.tone}>{category.label}</Badge>
          </span>
        )}
      </div>
      {hasValue && !category && isChildOrUnknownAge && (
        <span
          style={{
            fontSize: compact ? '9.5px' : '10.5px',
            color: 'var(--muted)',
            lineHeight: 1.3,
            marginTop: '3px',
            display: 'block',
          }}
        >
          {BMI_CHILD_NOTE}
        </span>
      )}
    </div>
  );
}
