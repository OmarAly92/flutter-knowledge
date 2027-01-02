#!/usr/bin/env node

import { readFileSync } from 'node:fs';
import { commandTurn } from '../mcp/command-turns.mjs';

try {
  const { session_id: session, cwd, tool_input: { command } = {} } = JSON.parse(readFileSync(0, 'utf8') || '{}');
  const permissionDecisionReason = commandTurn({ command, session, cwd });
  if (permissionDecisionReason) process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: 'PreToolUse', permissionDecision: 'deny', permissionDecisionReason } }));
} catch {
  process.exitCode = 0;
}
