import schema from '../../../openapi.json';

import { COLOURS, LOOK } from './colours';

it('has a look for each of the platform’s colours, in its order', () => {
  expect(COLOURS).toEqual(schema.components.schemas.Outcome.properties.colour.enum);
});

it('gives no two colours the same look', () => {
  for (const part of ['dot', 'tag', 'pill', 'card'] as const)
    expect(new Set(COLOURS.map((c) => LOOK[c][part])).size).toBe(COLOURS.length);
});
