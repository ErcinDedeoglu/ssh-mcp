# Execution contract

<!-- agent-kit:execution:begin -->
## Session-driven work

Read this before builds, test suites, executable proof/review loops,
uploads/downloads, migrations, training, batch campaigns, or background or
uncertain-duration work. Run long work as a background job: on DeepSeek
Harness, the shell tool's background mode or a background subagent, each of
which notifies the session when it ends. This contract grants no new tool or
goal permissions.

- Default to background. Foreground is only for proven-short, bounded checks
  — including parallel quick tool calls — and test/build commands already
  observed to finish in seconds. For anything substantial, uncertain-duration,
  never-observed-fast, or parallelizable, use `bash` with `run_in_background: true`
  or a background subagent for context-heavy work. Background commands have
  no default deadline: `timeoutMs` does not limit them. Bound the command
  itself when needed. Split independent units across jobs in the same turn
  instead of running them as sequential foreground calls.
  Never end a turn with a required long job still running foreground.
  Never use detached `nohup ... &`, shell `&`, or sleep-then-check
  loops to wait for completion. Choose the route from expected runtime and
  evidence, not the default shell timeout; waiting longer in the foreground
  is not a substitute for notified execution.
- A subagent waits for its own notice or collects the result directly.
  Where a host moves a subagent's foreground command to the background
  at its timeout (120 s when none is
  set) or after about 180 s, whichever is sooner, the subagent itself gets
  the completion notice when it ends. These times are host-specific.
  On DeepSeek Harness, keep the job id both on launch and when `bash` moves a
  foreground command to the background. Never poll with repeated reads,
  `job_list`, `tail`, `grep` or `ps`; never wait with `sleep` loops and never
  start a second copy while one runs.
- Launch independent jobs in the same turn, within safe resource limits; jobs
  sharing mutable outputs or needing another job's result are not independent.
  Do other independent work immediately — starting with preparing the next
  queued topic (read its files, draft its plan, stage its inputs) so it can
  launch when capacity frees. Change no file a running job reads. Read a log
  mid-run only if it enables work now, never to check for completion.
- A worker must collect every required shell job in the same run, before
  returning. Do not assume the parent or a later run can retrieve it. After
  the completion notice, use `job_output` to read its output once. Keep any
  output already delivered in the notice. If blocked on the job, call
  `job_output` with its `job_id`, `wait: true` and a bounded `timeout_ms`
  instead. A wait can expire or yield to input. `running` is not a result:
  stay in the run and use another bounded wait if still blocked.
- A lead waiting only for child agents may end the turn and let their
  notices start the next one (see Goals). Use `wait_agent` only where
  `use-subagents` allows it, never for a shell job. Collect your own
  required shell jobs first.
- If background tools are absent, use only a host-supported notified route
  with a finite timeout. If none exists, report the blocker.
- Treat the completion notification as evidence, not proof of task
  correctness. Verify required artifacts/assertions. "Timed out before
  completion" or a killed command is failure even if output was printed;
  inspect status/logs to diagnose it. Reading the output file fetches evidence
  or diagnoses, never asks whether a job is done. Report the final status
  and exit code of each required job, plus the test outcome. A launch or
  progress update is not a result. If evidence is missing, report the check
  as unverified. A builder must then return NOT READY.
- For multi-hour or hang-prone jobs, arm one alarm job beside the work:
  `sleep N; echo recheck` with `run_in_background: true`. Choose N from
  expected pace/risk (minutes, not seconds). Its notification
  schedules one bounded health check of pace, logs, and resource pressure; it
  is not the job's completion notice. Then re-arm once or intervene. Never
  build a rapid alarm loop. Where available, `job_list` identifies your jobs.
  Collect any needed evidence, then use `job_kill` on the specific obsolete
  or runaway job, not a broad `pkill`. Confirm the terminal status.
- Long-lived servers/watchers/tunnels the user asked for run in the background
  without a timeout; report the output path. Bounded readiness checks against
  a live server are the only shell-sleep exception; never use them to poll job
  completion. A DeepSeek Harness Host restart ends every running background
  job; rerun the ones still required.
- Goals: before an idle wait for child agents, pause an active goal if
  authorized. Identify a wait pause as such, not as a user pause. If goal
  tools require explicit user permission, obtain it rather than override
  the tool contract. Never auto-resume a user pause. An alarm alone does
  not justify resuming a goal. Verify results before closing the goal;
  do not close it while required jobs run.

The kit checker verifies this contract and its root pointer are installed;
it cannot prove runtime behavior. Report unavailable tools or notification
routing honestly. Do not claim a capability is active from file presence.
<!-- agent-kit:execution:end -->
