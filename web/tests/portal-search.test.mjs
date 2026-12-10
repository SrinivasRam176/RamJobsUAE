import assert from 'node:assert/strict';
import test from 'node:test';
import {portalSearchLinks} from '../src/portal-search.ts';

test('Senior DevOps Engineer generates the supplied Naukrigulf URL exactly', () => {
  const links = portalSearchLinks(' Senior DevOps Engineer ');
  assert.equal(links.find(link=>link.name==='Naukrigulf UAE').url,
    'https://www.naukrigulf.com/senior-devops-engineer-jobs-in-uae');
});

test('profile keywords stay within query values on the official board domains', () => {
  const role = 'DevOps & Platform Engineer';
  const links = portalSearchLinks(role, 'Dubai');
  const linkedin = new URL(links.find(link=>link.name==='LinkedIn UAE').url);
  const indeed = new URL(links.find(link=>link.name==='Indeed UAE').url);
  const jooble = new URL(links.find(link=>link.name==='Jooble UAE').url);
  assert.equal(linkedin.hostname, 'www.linkedin.com');
  assert.equal(linkedin.searchParams.get('keywords'), role);
  assert.equal(linkedin.searchParams.get('location'), 'Dubai');
  assert.equal(indeed.searchParams.get('q'), role);
  assert.equal(indeed.searchParams.get('l'), 'Dubai');
  assert.equal(jooble.searchParams.get('ukw'), role);
  assert.equal(jooble.searchParams.get('rgn'), 'Dubai');
  assert.equal(portalSearchLinks('')[0].url,'https://www.naukrigulf.com/jobs-in-uae');
});
