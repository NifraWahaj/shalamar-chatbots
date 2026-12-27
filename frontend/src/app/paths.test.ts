import { isSpaPath, safeNext } from './paths';

describe('safeNext', () => {
  it('keeps a page on this site', () => {
    expect(safeNext('/families?x=1')).toBe('/families?x=1');
  });
  it.each([null, '', 'https://evil.example', '//evil.example', '/\\evil.example', 'javascript:alert(1)'])(
    'sends %j to Triage Cases instead of another site',
    (next) => {
      expect(safeNext(next)).toBe('/admin');
    },
  );
});

describe('isSpaPath', () => {
  it('knows the pages this app draws', () => {
    expect(isSpaPath('/staff')).toBe(true);
    expect(isSpaPath('/families/')).toBe(true);
    expect(isSpaPath('/login?next=/admin')).toBe(true);
    expect(isSpaPath('/admin?id=abc')).toBe(true);
    expect(isSpaPath('/')).toBe(true);
    expect(isSpaPath('/pages/sample/clinic')).toBe(true);
  });
  it('leaves the server its own files', () => {
    expect(isSpaPath('/sources/paediatrics/imnci-2019#page=7')).toBe(false);
    expect(isSpaPath('/media/chest.png')).toBe(false);
    expect(isSpaPath('/pages/sample')).toBe(false);
  });
});
