# tests/e2e/ssh/AGENTS.md

## Chain

- Up: `../../../AGENTS.md`
- Down: (none)

## Overview

E2E test suite for SSH functionality. Requires Docker. ~40 test files + setup modules.

## Support files

| File | Purpose |
|------|---------|
| `../global-setup.ts` | Docker lifecycle per shard, port injection |
| `../isolated-home.setup.ts` | Empty `HOME`, so your `~/.ssh/known_hosts` cannot decide a test |
| `ssh.setup.ts` | `createTestContext`, `isDockerRunning`, `executeCommand`, `getShardPorts` |
| `port-forward.setup.ts`, `remote-forward.setup.ts` | Forwarding setup and TCP servers |
| `cli.helpers.ts` | Runs the built CLI |

## Test Context Pattern

```typescript
import { createTestContext, isDockerRunning, executeCommand, SessionKeeper } from './ssh.setup.js';

describe.skipIf(!isDockerRunning())('E2E Tests', () => {
  let ctx: TestContext;

  beforeAll(() => {
    ctx = createTestContext();
  });
  afterAll(() => {
    ctx.pool.clear();
  });

  it('test case', async () => {
    const session = new SessionKeeper(ctx.server1Config, { maxReconnectAttempts: 0 });
    await session.connect();
    const result = await executeCommand(session.client, 'echo hello');
    expect(result.stdout.trim()).toBe('hello');
    session.disconnect();
  });
});
```

## Available Test Servers

Ports are dynamic based on shard index (shown for shard 0):

| Config                          | Port (shard 0) | Auth             | User     |
| ------------------------------- | -------------- | ---------------- | -------- |
| `ctx.server1Config`             | 2222           | password         | testuser |
| `ctx.server2Config`             | 2223           | password         | admin    |
| `ctx.serverKeyConfig`           | 2224           | private key      | keyuser  |
| `ctx.serverKeyPassphraseConfig` | 2224           | key + passphrase | keyuser  |

Ports are calculated via `getShardPorts()` in `ssh.setup.ts`.

## Running Tests

```bash
bun run test:e2e              # Parallel with 8 shards (default)
bun run test:e2e:sequential   # Single shard for debugging
SHARDS=4 bun run test:e2e     # Custom shard count
bun run test:e2e:up           # Start Docker containers only
bun run test:e2e:run          # Run tests (assumes Docker running)
bun run test:e2e:down         # Stop Docker containers
```

### Shards

`scripts/run-e2e-parallel.sh` gives each shard its own Compose project (`ssh-mcp-e2e-<n>`) and ports.

Port allocation per shard:

| Shard | ssh-server-1 | ssh-server-2 | ssh-server-key |
| ----- | ------------ | ------------ | -------------- |
| 0     | 2222         | 2223         | 2224           |
| 1     | 3222         | 3223         | 3224           |

Formula: `(2 + shardIndex) * 1000 + offset` where offset is 222, 223, or 224.

## Adding New Tests

1. Choose appropriate test file by domain
2. Import from `./ssh.setup.js`
3. Use `describe.skipIf(!isDockerRunning())` wrapper
4. Use `createTestContext()` in beforeAll
5. Call `ctx.pool.clear()` in afterAll
6. Use `{ maxReconnectAttempts: 0 }` to disable reconnection in tests

## Conventions

**No reconnection in tests**: Pass `{ maxReconnectAttempts: 0 }` to prevent flaky tests.

**Always disconnect**: Call `session.disconnect()` at end of each test.

**Use executeCommand helper**: Handles stream collection and exit code.

**Check isDockerRunning**: All E2E tests skip automatically if Docker unavailable.

**Parallel sharding**: Tests can run in parallel across multiple shards via `bun run test:e2e`. Within a shard, tests run sequentially (`fileParallelism: false`).

**Use `remotePort: 0` for remote forwards**: Always use OS auto-assigned ports in tests to avoid port collisions across parallel shards.
