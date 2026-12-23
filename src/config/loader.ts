import * as fs from 'node:fs';
import * as path from 'node:path';
import Ajv from 'ajv';
import type { Config } from './types.js';
import { getConfigPath, findProjectConfig, hasExplicitConfigOverride } from './path.js';
import { packagePath } from '../package/package-root.js';

function getSchemaPath(): string {
  return packagePath('config.schema.json');
}

const GROUP_AND_OTHERS_PERMISSION_MASK = 0o077;

const CONFIG_TEMPLATE = {
  _comment:
    'SSH-MCP configuration - add your servers below, then delete the _comment fields. Keep this file at 0600 (chmod 600).',
  keys: {},
  servers: [],
  defaults: {
    timeouts: {
      connection: 10,
      command: 60,
      idle: 900,
    },
  },
};

function createTemplateConfig(configPath: string): void {
  const dir = path.dirname(configPath);
  if (!fs.existsSync(dir)) {
    fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  }

  const content = JSON.stringify(CONFIG_TEMPLATE, null, 2);
  fs.writeFileSync(configPath, content, { mode: 0o600 });
}

const GROUP_AND_OTHERS_WRITE_MASK = 0o022;

function checkPermissions(filePath: string, options: { strict?: boolean } = {}): void {
  const strict = options.strict ?? true;
  if (process.platform === 'win32') {
    return;
  }

  const stats = fs.statSync(filePath);
  const mode = stats.mode & 0o777;

  // Central config holds credentials outside any trust boundary: require 0600.
  // Project configs may be tracked in git, where 0600 is unrepresentable
  // (clones/checkouts yield 0644) - enforce no group/other WRITE instead;
  // read access to content already in git history adds no exposure.
  const violation = strict
    ? (mode & GROUP_AND_OTHERS_PERMISSION_MASK) !== 0
    : (mode & GROUP_AND_OTHERS_WRITE_MASK) !== 0;

  if (violation) {
    throw new Error(
      `Insecure file permissions on ${filePath}. ` +
        `Expected ${strict ? '0600' : 'no group/other write (0644 ok)'} or stricter, got ${mode.toString(8).padStart(4, '0')}. ` +
        `Run: chmod ${strict ? '600' : '644'} ${filePath}`,
    );
  }
}

function loadSchema(): object {
  const schemaPath = getSchemaPath();
  const schemaContent = fs.readFileSync(schemaPath, 'utf-8');
  return JSON.parse(schemaContent);
}

function validateConfig(config: unknown, schema: object): Config {
  const ajv = new Ajv({ allErrors: true, strict: false });
  const validate = ajv.compile(schema);

  if (!validate(config)) {
    const errors = validate.errors?.map((e) => `${e.instancePath || '/'}: ${e.message}`).join('; ');
    throw new Error(`Config schema validation failed: ${errors}`);
  }

  return config as Config;
}

function loadSingleConfig(configPath: string, options: { createTemplate: boolean }): Config {
  if (!fs.existsSync(configPath)) {
    if (options.createTemplate) {
      createTemplateConfig(configPath);
      // Fresh install: return the (empty) template config so commands can
      // render a helpful empty state instead of crashing
      return { ...CONFIG_TEMPLATE } as unknown as Config;
    }
    throw new Error(`Config file not found: ${configPath}`);
  }

  // Project configs may be git-tracked (0644 after checkout): non-strict mode
  checkPermissions(configPath, { strict: options.createTemplate });

  let rawConfig: unknown;
  try {
    const content = fs.readFileSync(configPath, 'utf-8');
    rawConfig = JSON.parse(content);
  } catch (error) {
    if (error instanceof SyntaxError) {
      throw new Error(`Invalid JSON in config file ${configPath}: ${error.message}`);
    }
    throw error;
  }

  const schema = loadSchema();
  if (!options.createTemplate) {
    // Project files may override only keys/defaults - allow zero servers
    const relaxed = JSON.parse(JSON.stringify(schema)) as {
      properties: { servers?: { minItems?: number } };
      required?: string[];
    };
    delete relaxed.properties?.servers?.minItems;
    relaxed.required = relaxed.required?.filter((r) => r !== 'servers');
    return validateConfig(rawConfig, relaxed);
  }
  return validateConfig(rawConfig, schema);
}

/** serverId -> file that defined it (set during loadConfig). */
const serverSources = new Map<string, string>();

/** Path of the config file owning a server (project or primary). */
export function getServerConfigPath(serverId: string): string | undefined {
  return serverSources.get(serverId);
}

type Defaults = NonNullable<Config['defaults']>;

function mergeDefaults(a: Defaults | undefined, b: Defaults | undefined): Defaults | undefined {
  if (!a) return b;
  if (!b) return a;
  return {
    ...a,
    ...b,
    timeouts: { ...a.timeouts, ...b.timeouts },
  };
}

export function loadConfig(options: { startDir?: string } = {}): Config {
  const primaryPath = getConfigPath();
  const primary = loadSingleConfig(primaryPath, { createTemplate: true });

  serverSources.clear();
  for (const server of primary.servers) {
    serverSources.set(server.id, primaryPath);
  }

  // Project-level overlay is disabled by explicit --config / SSH_MCP_CONFIG
  if (hasExplicitConfigOverride()) {
    return primary;
  }

  const projectPath = findProjectConfig(options.startDir ?? process.cwd());
  if (!projectPath) {
    return primary;
  }

  const project = loadSingleConfig(projectPath, { createTemplate: false });

  // Merge: project servers override by id, project keys win per name
  const byId = new Map(primary.servers.map((s) => [s.id, s]));
  for (const server of project.servers ?? []) {
    byId.set(server.id, server);
    serverSources.set(server.id, projectPath);
  }

  return {
    ...primary,
    keys: { ...primary.keys, ...project.keys },
    servers: Array.from(byId.values()),
    defaults: mergeDefaults(primary.defaults, project.defaults),
  };
}
