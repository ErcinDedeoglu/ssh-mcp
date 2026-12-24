// Gives e2e tests an empty home folder: the developer's ~/.ssh/known_hosts must not decide a test.
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';

if (!process.env.SSH_MCP_E2E_HOME) {
  process.env.DOCKER_CONFIG ??= path.join(os.homedir(), '.docker');
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ssh-mcp-e2e-home-'));
  process.env.SSH_MCP_E2E_HOME = home;
  process.env.HOME = home;
}
