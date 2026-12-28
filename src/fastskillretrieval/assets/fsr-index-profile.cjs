'use strict';

const fs = require('node:fs');
const path = require('node:path');
const { DatabaseSync } = require('node:sqlite');

const GENERATION = /^[0-9a-f]{12}$/;
// The distilled index published 32 hex digits under generations/ up to 0.4.2.
const DISTILLED = /^(?:[0-9a-f]{12}|[0-9a-f]{32})$/;
const STAGED = /^[a-zA-Z0-9._-]+$/;
const directory = file => fs.lstatSync(file).isDirectory();
const regular = file => fs.lstatSync(file).isFile();
const readJson = file => JSON.parse(fs.readFileSync(file, 'utf8'));

function projectRoot(cwd) {
  if (typeof cwd !== 'string' || !path.isAbsolute(cwd)) return null;
  const start = fs.realpathSync(cwd);
  if (!directory(start)) return null;
  let current = start;
  while (!fs.existsSync(path.join(current, '.git'))) {
    const parent = path.dirname(current);
    if (parent === current) return start;
    current = parent;
  }
  return current;
}

function safeDatabase(file, optional = false) {
  const stat = fs.lstatSync(file, { throwIfNoEntry: false });
  if (!stat) return optional;
  if (!stat.isFile()) return false;
  return ['-wal', '-shm', '-journal'].every(suffix => {
    const auxiliary = fs.lstatSync(file + suffix, { throwIfNoEntry: false });
    return !auxiliary || auxiliary.isFile();
  });
}

// Home that holds the base index and its sources for this event: the active generation published by
// fastskillretrieval.index_generations, or `home` itself (legacy layout) when there is none or it is not safe.
function resolveGeneration(home, agent) {
  try {
    const generations = path.join(home, 'g');
    const root = path.join(generations, agent);
    const pointer = path.join(root, 'current.json');
    if (![generations, root].every(directory) || !regular(pointer)) return home;
    const state = readJson(pointer);
    if (state?.version !== 1 || typeof state.generation !== 'string' || !GENERATION.test(state.generation)) return home;
    const active = path.join(root, state.generation);
    const index = path.join(active, 'index');
    const sources = path.join(active, 'sources');
    const folder = path.join(index, agent);
    if (![active, index, sources, folder, path.join(sources, agent)].every(directory)) return home;
    if (!['index.json', 'sources.json'].every(name => regular(path.join(folder, name))) ||
        !safeDatabase(path.join(folder, 'registry.sqlite3'))) return home;
    return active;
  } catch { return home; }
}

function resolveIndexProfile(home, agent, event, env) {
  const base = {home, profile: 'base'};
  if (agent !== 'claude' || env.FSR_DISTILLED_INDEX !== '1') return base;
  try {
    const project = projectRoot(event.cwd);
    if (!project) return base;
    const local = path.join(project, '.fsr');
    const root = path.join(local, 'experimental-index');
    const pointer = path.join(root, 'current.json');
    if (![local, root].every(directory) || !regular(pointer)) return base;
    const state = readJson(pointer);
    if (state?.version !== 1 || typeof state.generation !== 'string' || !DISTILLED.test(state.generation)) return base;
    const generations = path.join(root, state.generation.length === 12 ? 'g' : 'generations');
    if (!directory(generations)) return base;
    const active = path.join(generations, state.generation);
    const index = path.join(active, 'index');
    const sources = path.join(active, 'sources');
    const claude = path.join(index, 'claude');
    if (![active, index, sources, claude, path.join(sources, 'claude')].every(directory)) return base;
    const summaryFile = path.join(claude, 'index.json');
    const sourceFile = path.join(claude, 'sources.json');
    const registry = path.join(claude, 'registry.sqlite3');
    if (![summaryFile, sourceFile, path.join(claude, 'distilled-cues.json')].every(regular) ||
        !safeDatabase(registry) || !safeDatabase(path.join(claude, 'compound.sqlite3'), true)) return base;
    const summary = readJson(summaryFile);
    const sourceMap = readJson(sourceFile);
    if (summary?.generation !== state.generation || !/^[0-9a-f]{64}$/.test(summary?.signature) ||
        !sourceMap || typeof sourceMap !== 'object' || Array.isArray(sourceMap)) return base;
    const db = new DatabaseSync(registry, { readOnly: true });
    try {
      // A regular file is insufficient: only select a readable registry with its search table.
      db.prepare('SELECT c.id FROM capabilities c JOIN capability_fts f ON c.id=f.capability_id LIMIT 1').get();
    } finally { db.close(); }
    return {home: active, profile: 'distilled'};
  } catch { return base; }
}

function stagedSource(home, agent, id) {
  if (typeof id !== 'string' || !STAGED.test(id) || id === '.' || id === '..') return null;
  const dir = path.join(home, 'sources', agent, id);
  const file = path.join(dir, 'SKILL.md');
  if (!directory(dir) || !regular(file)) return null;
  return file;
}

module.exports = { resolveGeneration, resolveIndexProfile, stagedSource };
