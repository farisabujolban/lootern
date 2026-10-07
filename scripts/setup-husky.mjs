import { execFileSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import process from 'node:process';
import { fileURLToPath } from 'node:url';

const scriptDirectory = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(scriptDirectory, '..');
const expectedHooksPath = '.husky/_';
const huskyBinaryPath = path.join(repoRoot, 'node_modules', 'husky', 'bin.js');

function runGit(argumentsList) {
    return execFileSync('git', argumentsList, {
        cwd: repoRoot,
        encoding: 'utf8',
        stdio: ['ignore', 'pipe', 'pipe']
    }).trim();
}

function isGitRepository() {
    if (!existsSync(path.join(repoRoot, '.git'))) {
        return false;
    }

    try {
        return runGit(['rev-parse', '--is-inside-work-tree']) === 'true';
    } catch {
        return false;
    }
}

function getConfiguredHooksPath() {
    try {
        return runGit(['config', '--local', '--get', 'core.hooksPath']);
    } catch {
        return '';
    }
}

function setConfiguredHooksPath() {
    execFileSync('git', ['config', '--local', 'core.hooksPath', expectedHooksPath], {
        cwd: repoRoot,
        stdio: 'inherit'
    });
}

function installHusky() {
    if (!existsSync(huskyBinaryPath)) {
        throw new Error(`Expected Husky binary at ${huskyBinaryPath}`);
    }

    execFileSync(process.execPath, [huskyBinaryPath], {
        cwd: repoRoot,
        stdio: 'inherit'
    });
}

function main() {
    if (process.env.HUSKY === '0') {
        return;
    }

    if (!isGitRepository()) {
        return;
    }

    installHusky();

    if (getConfiguredHooksPath() === expectedHooksPath) {
        return;
    }

    setConfiguredHooksPath();
    // eslint-disable-next-line no-console -- Justification: It's useful to log when we change the git configuration.
    console.log(`husky - configured core.hooksPath to ${expectedHooksPath}`);
}

main();
