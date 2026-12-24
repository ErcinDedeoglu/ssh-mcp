import { createHmac } from 'node:crypto';
import { describe, expect, it } from 'vitest';
import { parseKnownHosts } from '../../../../src/ssh/hostkey/openssh-known-hosts.js';
import { createHostKey } from '../_fixtures/ssh-test-server.js';

describe('parseKnownHosts', () => {
  const { line: key, blob } = createHostKey();

  function trusts(line: string, host = 'example.com', port = 22): boolean {
    return parseKnownHosts(line, host, port).trusted.some((k) => k.equals(blob));
  }

  it.each([
    ['plain name', `example.com ${key}`],
    ['name in a list', `other,example.com,10.0.0.1 ${key} a comment`],
    ['different case', `Example.COM ${key}`],
    ['wildcard', `*.com ${key}`],
    ['Windows line ending', `example.com ${key}\r\n`],
  ])('matches a %s', (_name, line) => {
    expect(trusts(line)).toBe(true);
  });

  it.each([
    ['another host', `example.org ${key}`],
    ['a dot that is not a wildcard', `exampleXcom ${key}`],
    ['a negated pattern', `*.com,!example.com ${key}`],
    ['a comment', `#example.com ${key}`],
    ['a certificate authority', `@cert-authority example.com ${key}`],
    ['a damaged hash', `|1|abc ${key}`],
    ['an incomplete line', 'example.com ssh-ed25519'],
  ])('ignores %s', (_name, line) => {
    expect(trusts(line)).toBe(false);
  });

  it('uses [host]:port for other ports, and only for that port', () => {
    expect(trusts(`[example.com]:2222 ${key}`, 'example.com', 2222)).toBe(true);
    expect(trusts(`[example.com]:2222 ${key}`)).toBe(false);
    expect(trusts(`example.com ${key}`, 'example.com', 2222)).toBe(false);
  });

  it('matches hashed host names', () => {
    const salt = Buffer.from('0123456789abcdefghij');
    const hash = createHmac('sha1', salt).update('example.com').digest('base64');
    const line = `|1|${salt.toString('base64')}|${hash} ${key}`;
    expect(trusts(line)).toBe(true);
    expect(trusts(line, 'example.org')).toBe(false);
  });

  it('separates revoked keys', () => {
    const keys = parseKnownHosts(`@revoked example.com ${key}`, 'example.com', 22);
    expect(keys.trusted).toHaveLength(0);
    expect(keys.revoked).toHaveLength(1);
  });
});
