#!/usr/bin/env node

import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { isatty } from 'node:tty';
import { feedbackPage } from '../../../mcp/feedback-page.mjs';
import { KINDS, WEIGHTS, readFeedback, writeTicket } from '../../../mcp/feedback.mjs';
import { projectRoot } from '../../../mcp/project.mjs';

const FIELDS = ['kind', 'part', 'weight', 'title', 'happened', 'better'];
const HARNESSES = { CLAUDECODE: 'claude-code', GEMINI_CLI: 'gemini-cli', CURSOR_AGENT: 'cursor' };
const USAGE = `Write a ticket about the plugin itself, from inside the Flutter project:

node plugin_feedback.mjs <<'EOF'
kind: ${KINDS.join(' | ')}
part: the tool, skill, script or rule
weight: ${WEIGHTS.join(' | ')}
title: one line that says it all
happened: what it does now, with the words, file or command that show it, and what it cost you
better: what would have been right or better, and why
EOF

Read the tickets of one or more projects on one page, only those seen from a version on:

node plugin_feedback.mjs report <project> … --from 2.14.0`;

function told(text) {
  const found = {};
  let field;
  let margin;
  for (const line of text.split(/\r?\n/)) {
    const [, space, said, rest] = /^(\s*)(?:[-*]\s*)?\**(\w+)\**:\**\s?(.*)$/.exec(line) ?? [];
    const name = said?.toLowerCase();
    if (FIELDS.includes(name) && !(name in found) && space.length <= (margin ??= space.length)) {
      field = name;
      found[field] = rest;
    } else if (field) found[field] += `\n${line}`;
  }
  return Object.fromEntries(Object.entries(found).map(([name, value]) => [name, value.trim()]));
}

function taken(args, name) {
  const at = args.indexOf(name);
  return at < 0 ? undefined : (args.splice(at, 2)[1] ?? '');
}

function namesOf(folders) {
  const end = (folder, parts) => folder.split(/[/\\]/).slice(-parts).join('/');
  return folders.map((folder) => {
    let parts = 1;
    while (parts < folder.length && folders.some((other) => other !== folder && end(other, parts) === end(folder, parts))) parts += 1;
    return end(folder, parts);
  });
}

function report(args) {
  const from = taken(args, '--from');
  if (from !== undefined && !/^v?\d+(?:\.\d+)*$/.test(from)) {
    console.error('`--from` takes a version of the plugin, such as 2.14.0.');
    return 1;
  }
  const logs = args.map((path) => ({ path, log: readFeedback(resolve(path)) }));
  const missing = logs.filter(({ log }) => !log).map(({ path }) => path);
  if (missing.length > 0) console.error(`No feedback in ${missing.join(', ')}.`);
  const found = [...new Map(logs.flatMap(({ log }) => (log ? [[log.project, log.entries]] : [])))];
  const names = namesOf(found.map(([project]) => project));
  if (found.length > 0) process.stdout.write(feedbackPage(found.map(([, entries], index) => ({ name: names[index], entries })), { from }));
  return found.length > 0 ? 0 : 1;
}

function ticket(args) {
  const place = taken(args, '--project') ?? process.cwd();
  const root = projectRoot(place);
  if (!root) {
    console.error(`${place} is in no Flutter project. Name it with --project <folder>.`);
    return 1;
  }
  const harness = Object.entries(HARNESSES).find(([name]) => process.env[name])?.[1];
  const { answer, failed } = writeTicket(root, { ...told(readFileSync(0, 'utf8')), harness });
  if (failed) console.error(answer);
  else console.log(answer);
  return failed ? 1 : 0;
}

const [command, ...rest] = process.argv.slice(2);
if (command === 'report') process.exitCode = report(rest);
else if (isatty(0) || ['--help', '-h', 'help'].includes(command)) console.log(USAGE);
else process.exitCode = ticket(process.argv.slice(2));
