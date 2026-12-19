import { fhirFileName } from './api';

describe('the FHIR file name', () => {
  it('is triage, the day of the check and its id, with no name in it', () => {
    expect(fhirFileName('4a7f55286dd546c3bb8fff68ab409e0f', '2025-11-11T09:30:00')).toBe(
      'triage-2025-11-11-4a7f55286dd546c3bb8fff68ab409e0f.json',
    );
  });
});
