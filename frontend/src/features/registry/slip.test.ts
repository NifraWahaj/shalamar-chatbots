import type { IssuedCode } from './codes';
import { slipPage } from './slip';

const code = (slipLine: string[]): IssuedCode => ({
  phone: '923000000000',
  relation: 'Mother',
  name: 'Child A',
  code: 'AB12CD',
  qr_url: '',
  chatbot: 'Paediatrics',
  slip_line: slipLine,
});

const langs = (html: string) =>
  [...html.matchAll(/<span class="rtl" lang="(\w+)" dir="rtl">/g)].map((m) => m[1]);

describe('the code slip', () => {
  it('marks every Urdu passage as Urdu', async () => {
    const page = await slipPage([code(['For the child', 'بچے کے لیے', 'بچے لئی'])], 24, 'ur');
    expect(langs(page).length).toBeGreaterThan(4);
    expect(new Set(langs(page))).toEqual(new Set(['ur']));
  });

  it('marks every Punjabi passage as Punjabi', async () => {
    const page = await slipPage([code(['For the child', 'بچے کے لیے', 'بچے لئی'])], 24, 'pa');
    expect(new Set(langs(page))).toEqual(new Set(['pa']));
  });

  it('marks a chatbot line with no Punjabi as the Urdu it falls back to', async () => {
    const page = await slipPage([code(['For the child', 'بچے کے لیے'])], 24, 'pa');
    expect(page).toContain('<span class="rtl" lang="ur" dir="rtl">بچے کے لیے</span>');
  });

  it('leaves no local-language passage unmarked', async () => {
    const page = await slipPage([code(['For the child', 'بچے کے لیے', 'بچے لئی'])], 24, 'pa');
    expect(page).not.toContain('<span class="rtl">');
  });
});
