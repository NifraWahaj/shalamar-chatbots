import { families, number } from '@/test/fixtures';

import { accessText, age, fmtPhone, matches, visibleFamilies } from './logic';

describe('fmtPhone and age', () => {
  it('writes a Pakistani number the local way', () => {
    expect(fmtPhone('923001234567')).toBe('0300 1234567');
    expect(fmtPhone('441234567890')).toBe('441234567890');
  });
  it('gives months under two years, then years', () => {
    expect(age(8)).toBe('8 mo');
    expect(age(23)).toBe('23 mo');
    expect(age(38)).toBe('3 yr');
    expect(age(null)).toBe('');
  });
});

describe('accessText', () => {
  it('says nothing more for an active number: access lasts the whole pilot', () => {
    expect(accessText(number('92300'))).toBeNull();
  });
  it("says a number is waiting for a child's code (there is no family code)", () => {
    expect(accessText(number('92300', { state: 'awaiting_otp', code_expired: true }))).toEqual({
      text: "Waiting for a child's code",
      warn: false,
    });
  });
  it('says nothing for a switched-off number', () => {
    expect(accessText(number('92300', { state: 'disabled' }))).toBeNull();
  });
});

describe('search', () => {
  const [khan, test] = families as [(typeof families)[0], (typeof families)[0]];
  it('finds a family by any part of a number, written either way', () => {
    expect(matches(khan, '2223')).toBe(true);
    expect(matches(khan, '0300 111')).toBe(true);
    expect(matches(test, '2223')).toBe(false);
  });
  it("finds a family by a child's name or MR, ignoring case", () => {
    expect(matches(khan, 'hina')).toBe(true);
    expect(matches(test, 'mr-test-102')).toBe(true);
  });
  it('finds a family by its last four digits, even when they start with 0', () => {
    expect(matches({ ...khan, numbers: [{ ...khan.numbers[0]!, phone: '923001230759' }] }, '0759')).toBe(
      true,
    );
  });
  it('a word with no digits does not match every number', () => {
    expect(matches(test, 'zzz')).toBe(false);
  });
  it('keeps the families matching the search, in order', () => {
    expect(visibleFamilies([test, khan], '').map((f) => f.phone)).toEqual([test.phone, khan.phone]);
    expect(visibleFamilies([test, khan], 'Hina').map((f) => f.phone)).toEqual([khan.phone]);
  });
});
