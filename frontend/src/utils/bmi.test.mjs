import test from 'node:test';
import assert from 'node:assert/strict';
import {
  calculateBmi,
  formatBmiValue,
  getAgeAtDate,
  getBmiCategory,
  resolveDisplayBmi,
} from './bmi.ts';

test('BMI calculation matches required fixtures and edge cases', () => {
  assert.equal(calculateBmi('170', '70'), 24.2);
  assert.equal(calculateBmi('160', '50'), 19.5);
  assert.equal(calculateBmi('150', '100'), 44.4);

  // Decimals, whitespace, and unit suffixes
  assert.equal(calculateBmi(' 170 cm ', ' 70 kg '), 24.2);
  assert.equal(calculateBmi('1.70 m', '70'), 24.2);
  assert.equal(calculateBmi('168.5', '64.5'), 22.7);

  // Half-up rounding on exact x.x5 boundary: 48.256 / 1.6^2 = 18.85 -> 18.9
  assert.equal(calculateBmi('160', '48.256'), 18.9);

  // Invalid, blank, zero, negative, text, out-of-range
  assert.equal(calculateBmi('', '70'), null);
  assert.equal(calculateBmi('170', ''), null);
  assert.equal(calculateBmi(null, '70'), null);
  assert.equal(calculateBmi('0', '70'), null);
  assert.equal(calculateBmi('170', '0'), null);
  assert.equal(calculateBmi('-170', '70'), null);
  assert.equal(calculateBmi('170', '-70'), null);
  assert.equal(calculateBmi('abc', '70'), null);
  assert.equal(calculateBmi('NaN', '70'), null);
  assert.equal(calculateBmi('Infinity', '70'), null);
  assert.equal(calculateBmi('29.9', '70'), null);
  assert.equal(calculateBmi('250.1', '70'), null);
  assert.equal(calculateBmi('170', '0.9'), null);
  assert.equal(calculateBmi('170', '400.1'), null);

  assert.equal(formatBmiValue(null), '--');
  assert.equal(formatBmiValue(24.2), '24.2');
});

test('BMI category schemes and age rules match backend', () => {
  assert.equal(getBmiCategory(18.4, 30, 'asia_pacific')?.label, 'Underweight');
  assert.equal(getBmiCategory(18.5, 30, 'asia_pacific')?.label, 'Normal');
  assert.equal(getBmiCategory(22.9, 30, 'asia_pacific')?.label, 'Normal');
  assert.equal(getBmiCategory(23.0, 30, 'asia_pacific')?.label, 'Overweight');
  assert.equal(getBmiCategory(24.9, 30, 'asia_pacific')?.label, 'Overweight');
  assert.equal(getBmiCategory(25.0, 30, 'asia_pacific')?.label, 'Obese');

  assert.equal(getBmiCategory(24.2, 30, 'who')?.label, 'Normal');
  assert.equal(getBmiCategory(25.0, 30, 'who')?.label, 'Overweight');
  assert.equal(getBmiCategory(29.9, 30, 'who')?.label, 'Overweight');
  assert.equal(getBmiCategory(30.0, 30, 'who')?.label, 'Obese');

  assert.equal(getBmiCategory(24.2, 17, 'asia_pacific'), null);
  assert.equal(getBmiCategory(24.2, null, 'who'), null);

  assert.equal(getAgeAtDate('2008-12-23', '2026-12-22T10:00:00Z'), 17);
  assert.equal(getAgeAtDate('2008-12-22', '2026-12-22T10:00:00Z'), 18);

  const oldVisit = resolveDisplayBmi(
    { height: '170', weight: '70', bloodPressure: '120/80', pulse: '72', temperature: '36.8', oxygenSaturation: '98%' },
    { birthDate: '1990-01-01', atDate: '2026-01-01T10:00:00Z', scheme: 'asia_pacific' },
  );
  assert.equal(oldVisit.bmi, 24.2);
  assert.equal(oldVisit.category?.label, 'Overweight');
});
