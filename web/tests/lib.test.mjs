import assert from 'node:assert/strict';
import test from 'node:test';
import { formatDate, labelInitials, outcome, safeLink } from '../src/lib.ts';

test('company initials and dates reflect supplied data', () => {
  assert.equal(labelInitials('Emirates Group'), 'EG');
  assert.equal(labelInitials('Careem'), 'CA');
  assert.equal(formatDate('2026-12-10T22:00:00Z'), 'Dec 10');
  assert.equal(formatDate('invalid'), 'Date unavailable');
});

test('only links for HTTP and HTTPS are rendered', () => {
  assert.equal(safeLink('javascript:alert(1)'), undefined);
  assert.equal(safeLink('data:text/html,x'), undefined);
  assert.equal(safeLink('https://example.com/job'), 'https://example.com/job');
});

test('Microsoft acceptance stays distinct from uncertainty and manual receipts', () => {
  assert.equal(outcome('accepted'), 'Accepted by Microsoft');
  assert.equal(outcome('unconfirmed'), 'Unconfirmed');
  assert.equal(outcome('confirmed_manual'), 'Employer receipt recorded');
});
