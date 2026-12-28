import { spawn } from 'node:child_process';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const scriptDir = dirname(fileURLToPath(import.meta.url));
const rootDir = resolve(scriptDir, '..', '..');
const tauriJs = resolve(rootDir, 'frontend', 'node_modules', '@tauri-apps', 'cli', 'tauri.js');

const child = spawn(process.execPath, [tauriJs, ...process.argv.slice(2)], {
  cwd: rootDir,
  stdio: 'inherit',
});

child.on('error', (err) => {
  console.error('[tauri-cli wrapper] Failed to launch Tauri CLI:', err.message);
  process.exit(1);
});

child.on('exit', (code, signal) => {
  if (signal) {
    process.kill(process.pid, signal);
    return;
  }
  process.exit(code ?? 1);
});
