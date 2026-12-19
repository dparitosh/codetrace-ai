"""Verify a clean install end to end, on Windows, macOS or Linux.

Copies the tracked checkout (no .venv, node_modules, data or local settings)
into a temporary directory, installs it with the same installer users run, and
runs every suite: backend tests, frontend type-check, lint, tests and build.
Use it before a release or from any CI runner:

    python scripts/verify_clean_install.py            # temporary copy, removed afterwards
    python scripts/verify_clean_install.py --keep     # keep the copy for inspection
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {'.git', '.venv', 'node_modules', 'data', 'logs', 'temp', '.runtime', '__pycache__', '.pytest_cache',
        'dist', '.env.local', '.env'}
WINDOWS = os.name == 'nt'


def copy_checkout(target: Path) -> None:
    def ignore(directory, names):
        return {name for name in names if name in SKIP or name.endswith('.egg-info')}
    shutil.copytree(ROOT, target, ignore=ignore)


def run(step: str, command, cwd: Path) -> float:
    print(f'\n=== {step}\n$ {" ".join(map(str, command))}', flush=True)
    started = time.monotonic()
    subprocess.run(command, cwd=cwd, check=True, shell=False)
    return time.monotonic() - started


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--keep', action='store_true', help='keep the temporary installation')
    parser.add_argument('--python', default=sys.executable, help='Python used to create the virtual environment')
    args = parser.parse_args()
    workspace = Path(tempfile.mkdtemp(prefix='codetrace-clean-install-'))
    checkout = workspace / 'codetrace'
    timings = {}
    try:
        copy_checkout(checkout)
        npm = shutil.which('npm.cmd' if WINDOWS else 'npm') or 'npm'
        npx = shutil.which('npx.cmd' if WINDOWS else 'npx') or 'npx'
        if WINDOWS:
            shell = shutil.which('pwsh') or shutil.which('powershell') or 'powershell'
            timings['install'] = run('Install', [shell, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                                                 str(checkout / 'install.ps1'), '-PythonPath', args.python, '-Dev'], checkout)
            python = checkout / '.venv' / 'Scripts' / 'python.exe'
        else:
            env_python = {'PYTHON': args.python}
            print(f'\n=== Install\n$ bash install.sh --dev', flush=True)
            started = time.monotonic()
            subprocess.run(['bash', 'install.sh', '--dev'], cwd=checkout, check=True, env={**os.environ, **env_python})
            timings['install'] = time.monotonic() - started
            python = checkout / '.venv' / 'bin' / 'python'
        timings['backend tests'] = run('Backend tests', [str(python), '-m', 'pytest', '-q'], checkout)
        frontend = checkout / 'frontend'
        timings['type-check'] = run('Frontend type-check', [npm, 'run', 'type-check'], frontend)
        timings['lint'] = run('Frontend lint', [npm, 'run', 'lint'], frontend)
        timings['frontend tests'] = run('Frontend tests', [npx, 'vitest', 'run', '--maxWorkers=1'], frontend)
        timings['build'] = run('Frontend build', [npm, 'run', 'build'], frontend)
    except subprocess.CalledProcessError as error:
        print(f'\nFAILED: {error}', file=sys.stderr)
        print(f'Installation kept at {checkout}', file=sys.stderr)
        return 1
    finally:
        if args.keep:
            print(f'\nInstallation kept at {checkout}')
    print('\nClean install verified:')
    for step, seconds in timings.items():
        print(f'  {step:<16} {seconds:6.1f}s')
    if not args.keep:
        shutil.rmtree(workspace, ignore_errors=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
