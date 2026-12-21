import { expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { parseArgs, parseFeet, parsePrice, search } from './gharmap.mjs';

it('reads feet and prices', () => {
  expect(parseFeet("11'3")).toBe(11.25);
  expect(parseFeet('11.25')).toBe(11.25);
  expect(parsePrice('3cr')).toBe(3e7);
  expect(parsePrice('90L')).toBe(9e6);
});

it('finds Lahore societies with 2 bed rents under Rs 60k', () => {
  const city = JSON.parse(readFileSync(new URL('../web/public/data/lahore.json', import.meta.url)));
  const o = parseArgs(['--rent', '--bhk', '2', '--max-rent', '60k', '--type', 'society']);
  const rows = search(city, o);
  expect(rows.length).toBeGreaterThan(10);
  expect(rows.every((r) => r.s.kind === 'society')).toBe(true);
});

it('reads monthly rent', () => {
  expect(parsePrice('80k')).toBe(80000);
  expect(parseArgs(['--max-rent', '80k']).crit).toMatchObject({ mode: 'rent', maxRent: 80000 });
});
