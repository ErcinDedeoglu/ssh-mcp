import { createInterface } from 'node:readline/promises';
import type { Command } from 'commander';
import { inspectHostKey, type TrustHostResult } from '../../actions/trust-host.js';
import { buildCliDeps, cleanupCli } from '../context.js';
import { report } from '../output.js';

async function confirm(question: string): Promise<boolean> {
  const prompt = createInterface({ input: process.stdin, output: process.stdout });
  try {
    return (await prompt.question(question)).trim().toLowerCase() === 'yes';
  } finally {
    prompt.close();
  }
}

/** Returns the exit code. Only a person at a terminal can accept a key; scripts and agents cannot. */
async function decide(host: TrustHostResult): Promise<number> {
  console.log(`${host.serverId} (${host.address})`);
  if (host.expected.length > 0)
    console.log(`  on record: ${host.expected.join('\n             ')}`);
  console.log(`  presented: ${host.presented}`);

  if (host.verdict === 'trusted') {
    console.log('Already trusted. Nothing to do.');
    return 0;
  }
  if (host.verdict === 'unchecked') {
    console.log('"hostKeyCheck" is "off" for this server, so no key is checked or saved.');
    return 0;
  }
  if (host.verdict === 'revoked') {
    console.error('This key is marked @revoked in ~/.ssh/known_hosts. Not saved.');
    return 1;
  }
  if (!process.stdin.isTTY || !process.stdout.isTTY) {
    console.error('Not saved: run this in a terminal and confirm the fingerprint yourself.');
    return 1;
  }

  console.log('Compare it with the fingerprint shown on the server or by whoever runs it, e.g.:');
  console.log('  for f in /etc/ssh/ssh_host_*_key.pub; do ssh-keygen -lf "$f"; done');
  if (!(await confirm('Trust the presented key from now on? Type yes to confirm: '))) {
    console.error('Not saved.');
    return 1;
  }
  host.accept();
  console.log('Saved.');
  return 0;
}

export function registerTrustCommand(program: Command): void {
  const trust = program
    .command('trust')
    .description("Compare and accept a server's host key, e.g. after a rebuild (asks first)")
    .argument('<serverId>', 'server ID from config')
    .option('--via <jumpServerId>', 'reach the server through a jump host');
  trust.action(async (serverId: string, options: { via?: string }) => {
    const deps = buildCliDeps();
    try {
      const outcome = await inspectHostKey({ serverId, via: options.via }, deps);
      process.exitCode = outcome.ok ? await decide(outcome.data) : report(outcome, false);
    } finally {
      cleanupCli(deps);
    }
  });
}
