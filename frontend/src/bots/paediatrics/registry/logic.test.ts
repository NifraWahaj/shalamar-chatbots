import { age } from './logic';

describe('age', () => {
  it('gives months under two years, then years', () => {
    expect(age(8)).toBe('8 mo');
    expect(age(23)).toBe('23 mo');
    expect(age(38)).toBe('3 yr');
    expect(age(null)).toBe('');
  });
});
