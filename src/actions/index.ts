export type { ActionDeps, ActionOutcome, ActionData } from './types.js';
export { failureFrom } from './types.js';

export {
  ensureConnected,
  refreshConfig,
  connectionFailure,
  type ConnectionErrorInfo,
  type EnsureConnectedResult,
  type EnsureConnectedSuccess,
  type EnsureConnectedFailure,
  type EnsureConnectedDeps,
} from './ensure-connected.js';
export { getOrCreateShell, resolveTimeoutMs, resolveStallTimeoutMs } from './shell-acquisition.js';

export { listServers, type ServerInfo } from './list-servers.js';
export { executeCommand, type ExecuteInput, type ExecuteResult } from './execute.js';
export {
  executeBackground,
  type ExecuteBackgroundInput,
  type ExecuteBackgroundResult,
} from './execute-background.js';
export { checkJob, type CheckJobInput } from './check-job.js';
export { cancelJob, type CancelJobInput } from './cancel-job.js';
export { uploadFile, type UploadInput, type UploadResult } from './upload.js';
export { downloadFile, type DownloadInput, type DownloadResult } from './download.js';
export {
  connectionStatus,
  formatDuration,
  type ConnectionHealthStatus,
  type ConnectionStatusInput,
} from './connection-status.js';
export { forwardPort, type ForwardPortInput, type ForwardPortResult } from './forward-port.js';
export { closeForward, type CloseForwardInput, type CloseForwardResult } from './close-forward.js';
export { listForwards, type ListForwardsInput, type ListForwardsResult } from './list-forwards.js';
export {
  forwardRemotePort,
  type ForwardRemotePortInput,
  type ForwardRemotePortResult,
} from './forward-remote-port.js';
export {
  closeRemoteForwardAction,
  type CloseRemoteForwardInput,
  type CloseRemoteForwardResult,
} from './close-remote-forward.js';
export { inspectHostKey, type TrustHostInput, type TrustHostResult } from './trust-host.js';
export { jumpConnect, type JumpConnectInput, type JumpConnectResult } from './jump-connect.js';
export { disconnectServer, type DisconnectInput, type DisconnectResult } from './disconnect.js';
export {
  getConsoleHistory,
  type GetConsoleHistoryInput,
  type GetConsoleHistoryResult,
} from './get-console-history.js';

export { JobStore, type JobMeta } from '../ssh/job/job-store.js';
