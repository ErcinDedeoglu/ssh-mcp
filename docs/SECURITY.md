# Security Guidelines

## Overview

This document outlines the security model, threat considerations, and best practices for the SSH MCP server.

## Not implemented

Do not rely on these. They are tracked in [TODO.md](TODO.md).

- **Pool limits**: `maxConnections` and `reuseConnections` pass config validation but nothing reads them.
- **Client isolation**: the server has one connection pool per process.
- **Audit logging**: connections and commands are not logged.
- **Command restrictions**: any command the SSH user may run will run.

## SSH Host Keys

ssh-mcp checks every server's host key before it sends any credential: in the CLI, the MCP server, background jobs, reconnects and through jump hosts.

| Situation | Result |
|---|---|
| Key matches `~/.ssh/known_hosts` or the key ssh-mcp saved | Connects |
| First connection to an unknown server | Connects, saves the key, shows its fingerprint once |
| Key differs from every known one, or is marked `@revoked` | Refused (`host_key_rejected`), no credentials sent, no reconnect attempts |

- **First connection**: it is trusted without proof. An attacker already in place at that moment is not detected. To rule that out, connect once with `ssh` and check the fingerprint, or compare the one ssh-mcp shows.
- **After a legitimate change**: run `ssh-mcp trust <server>` in a terminal, compare the fingerprints and type `yes`. It never saves a key without a terminal, and it is not an MCP tool. This stops accidents, not an agent that can write your files: anything running as your user can edit the saved keys.
- **Storage**: `known-hosts.jsonl` next to the config file, mode 0600. `known_hosts` is only read; host certificates (`@cert-authority`) and the system-wide file are ignored.
- **Damaged file**: connections are refused and the message names the line. If the file cannot be written, the connection works and says that the key was not saved.
- **Turning it off**: `"hostKeyCheck": "off"` on a server accepts any key. Only for servers that are rebuilt all the time on a trusted network.

## Threat Model

### Assets Protected
- SSH credentials (passwords, private keys, passphrases)
- Remote server access
- Command execution capabilities
- File system access on remote servers

### Threat Actors
- **Malicious MCP clients**: Unauthorized applications attempting to use the MCP server
- **Local attackers**: Users with access to the host machine running the MCP server
- **Network attackers**: Interceptors of network traffic between MCP server and SSH hosts
- **Log aggregators**: Systems that collect and store application logs

### Attack Vectors
1. **Credential exposure**: Config file read by unauthorized users
2. **Credential leakage**: Passwords/keys logged in error messages or debug output
3. **Path traversal**: Malicious file paths in commands exposing sensitive data
4. **Command injection**: Unsafe command construction leading to arbitrary execution
5. **Connection hijacking**: Reuse of pooled connections by unauthorized clients

## Credential Handling

### Storage Requirements

**CRITICAL**: The configuration file MUST have restrictive permissions:

```bash
chmod 0600 ~/.ssh-mcp/config.json
```

**Rationale**: Prevents other users on the system from reading SSH credentials.

**Verification**:
```bash
ls -la ~/.ssh-mcp/config.json
# Expected: -rw------- (0600)
```

### Authentication Methods

#### SSH Keys (RECOMMENDED)
- **Preferred**: Use SSH key-based authentication
- **Key permissions**: Private key files MUST have 0600 permissions
- **Passphrase protection**: Use encrypted keys with passphrases when possible
- **Key rotation**: Rotate SSH keys periodically (every 90 days recommended)

Example:
```json
{
  "auth": {
    "privateKey": "/home/user/.ssh/id_ed25519",
    "passphrase": "strong-passphrase-here"
  }
}
```

#### Password Authentication (NOT RECOMMENDED)
- **Use only for**: Development/testing environments
- **Never use for**: Production systems
- **Risk**: Passwords stored in plaintext in config file

Example:
```json
{
  "auth": {
    "password": "temporary-dev-password"
  }
}
```

### Credential Lifecycle

1. **Loading**: The config is read at startup and on later reloads (`list_servers`, reconnects); permissions are checked on each load
2. **Runtime**: Credentials stay in process memory; they are not actively wiped
3. **Rotation**: Edit the config, then restart the server so open connections use the new credentials

## Error Sanitization Rules

### NEVER Log These Values

**Forbidden in logs/errors**:
- Passwords (`auth.password`)
- Private key contents
- Passphrases (`auth.passphrase`)
- Full file paths containing usernames (sanitize to relative paths)
- SSH session tokens/cookies

### Sanitization Examples

#### ❌ WRONG - Exposes credentials
```javascript
logger.error(`Failed to connect with password: ${config.auth.password}`);
logger.error(`SSH key not found: ${config.auth.privateKey}`);
```

#### ✅ CORRECT - Sanitized output
```javascript
logger.error(`Failed to connect to ${serverId} (auth method: password)`);
logger.error(`SSH key not found: ${sanitizePath(config.auth.privateKey)}`);
```

### Path Sanitization

**Rule**: Replace absolute paths with relative or masked versions

```javascript
// Input:  /home/alice/.ssh/id_rsa
// Output: ~/.ssh/id_rsa

// Input:  /var/secrets/production.key
// Output: <config-dir>/production.key
```

### Error Message Template

```
Error: [Operation] failed for server [serverId]
Reason: [Sanitized error message]
Auth method: [password|privateKey]
Timestamp: [ISO 8601]
```

**Example**:
```
Error: SSH connection failed for server prod-web-01
Reason: Connection timeout after 10s
Auth method: privateKey
Timestamp: 2026-01-28T17:45:00Z
```

## Timeout Configurations

### Connection Timeout
- **Default**: 10 seconds
- **Range**: 1-300 seconds
- **Purpose**: Prevent indefinite hangs on unreachable hosts
- **Security impact**: Limits exposure time during connection attempts

### Command Timeout
- **Default**: 60 seconds
- **Range**: 1-3600 seconds
- **Purpose**: Prevent runaway commands from consuming resources
- **Security impact**: Mitigates denial-of-service via long-running commands

### Idle Timeout
- **Default**: 900 seconds (15 minutes)
- **Range**: 60-7200 seconds
- **Purpose**: Close inactive connections to free resources
- **Security impact**: Reduces window for connection hijacking

### Configuration Example

```json
{
  "timeouts": {
    "connection": 10,
    "command": 60,
    "idle": 900
  }
}
```

## Network Security

### Transport Layer
- **MCP communication**: Stdio (local process) only
- **SSH communication**: Encrypted via SSH protocol (port 22 or custom)

## Incident Response

### Credential Compromise
1. **Immediate**: Revoke compromised SSH keys on all servers
2. **Rotate**: Generate new SSH keys with different passphrases
3. **Audit**: Review the SSH logs on each server (ssh-mcp keeps none)
4. **Update**: Deploy new config with rotated credentials
5. **Restart**: Restart MCP server to clear old credentials from memory

### Unauthorized Access Detected
1. **Isolate**: Disconnect affected server from config
2. **Investigate**: Review the SSH logs on the server
3. **Remediate**: Patch vulnerabilities, rotate credentials
4. **Monitor**: Increase sshd log verbosity temporarily

## Compliance Checklist

- [ ] Config file has 0600 permissions
- [ ] SSH private keys have 0600 permissions
- [ ] No credentials in log files
- [ ] Error messages sanitized (no passwords/keys)
- [ ] No server has `hostKeyCheck` set to `off` without a reason
- [ ] Timeouts configured (connection, command, idle)
- [ ] Incident response plan documented

## References

- [SSH Protocol Security Best Practices](https://www.ssh.com/academy/ssh/protocol)
- [OWASP Logging Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)
- [CIS SSH Hardening Guidelines](https://www.cisecurity.org/)
