import { staffList, staffOptions } from '@/test/fixtures';

import { sortStaff } from './api';
import { jobTitleName, jobTitlesByDepartment, roleTitles } from './options';

it('lists active accounts first, then by name', () => {
  expect(sortStaff(staffList).map((s) => s.name)).toEqual([
    'Ayesha Admin',
    'Fatima Front Desk',
    'Saad Consultant',
    'Bilal Former',
  ]);
});

it('offers job titles by department, most senior first', () => {
  expect(jobTitlesByDepartment(staffOptions).map((g) => [g.department, g.titles.map((j) => j.id)])).toEqual([
    ['Paediatrics', ['hod', 'consultant']],
    ['Front desk', ['registration_officer']],
  ]);
  expect(jobTitleName(staffOptions, '')).toBe('No job title');
  expect(roleTitles(staffOptions, ['doctor', 'system_admin'])).toBe('Doctor, System Administrator');
});
