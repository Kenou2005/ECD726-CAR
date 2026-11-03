#!/usr/bin/env python3
"""Restore pinned source dependencies without replacing existing work."""

import json
from pathlib import Path
import subprocess


def git(*args):
    return subprocess.check_output(['git', *map(str, args)], text=True).strip()


def main():
    workspace = Path(__file__).resolve().parents[1]
    # JSON is also valid YAML, so vcstool can consume the same manifest.
    manifest = json.loads((workspace / 'dependencies.repos').read_text())
    dependency = manifest['repositories']['vesc']
    destination = workspace / 'src' / 'vesc'
    revision = dependency['version']

    if not destination.exists():
        subprocess.run(
            ['git', 'clone', '--no-checkout', '--', dependency['url'], str(destination)],
            check=True)
        subprocess.run(['git', '-C', str(destination), 'checkout', '--detach', revision],
                       check=True)

    if Path(git('-C', destination, 'rev-parse', '--show-toplevel')).resolve() != destination:
        raise SystemExit(f'{destination} must be its own Git checkout; leaving it unchanged.')
    actual = git('-C', destination, 'rev-parse', 'HEAD')
    if actual != revision:
        raise SystemExit(
            f'Existing VESC checkout is at {actual}, expected {revision}. '
            'No existing checkout was reset or switched.')

    # Our guards perform steering control; the upstream Ackermann conversion
    # remains disabled until speed and physical steering angles are calibrated.
    for package in ('vesc', 'vesc_ackermann'):
        (destination / package / 'COLCON_IGNORE').touch(exist_ok=True)
    print(f'Verified VESC dependency at {revision}; upstream Ackermann packages excluded.')


if __name__ == '__main__':
    main()
