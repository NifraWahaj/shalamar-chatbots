import { consentText, fmtPhone, inSentence, wholeNumber } from './logic';

describe('the registry in words', () => {
  it('writes a Pakistani number the local way', () => {
    expect(fmtPhone('923001234567')).toBe('0300 1234567');
    expect(fmtPhone('441234567890')).toBe('441234567890');
  });
  it('knows a whole number from part of one', () => {
    expect(wholeNumber('0300 123')).toBe(false);
    expect(wholeNumber('0300 1234567')).toBe(true);
  });
  it('writes a label inside a sentence, keeping MR as it is', () => {
    expect(inSentence('Date of birth')).toBe('date of birth');
    expect(inSentence('MR number')).toBe('MR number');
  });
  it('says where consent stands, a withdrawn one too', () => {
    expect([null, 'agreed', 'declined', 'withdrawn'].map(consentText)).toEqual([
      'Consent pending',
      'Consent given',
      'Consent declined',
      'Consent withdrawn',
    ]);
  });
});
