#!/usr/bin/env python3
"""Focused owned-overlay checks against the built JVM distribution."""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
java = Path(os.environ.get('JAVA_HOME', '')) / 'bin' / ('java.exe' if os.name == 'nt' else 'java')
javac = java.with_name('javac.exe' if os.name == 'nt' else 'javac')
# Java classpath wildcards avoid Windows' command-line length limit.
jar_dirs = sorted({p.parent for p in (ROOT / 'dist/quarkus-app').rglob('*.jar')})
classpath = os.pathsep.join(str(p / '*') for p in jar_dirs)
assert classpath, 'Build the JVM distribution first'
with tempfile.TemporaryDirectory(prefix='gcpsim-error-json-') as temp:
    subprocess.run([str(javac), '-encoding', 'UTF-8', '-cp', classpath, '-d', temp,
                    str(ROOT / 'src/main/java/ai/lmctl/gcpsim/ErrorJson.java'),
                    str(ROOT / 'tests/java/ErrorJsonTest.java'),
                    str(ROOT / 'tests/java/PermissionFilterTest.java')], check=True)
    subprocess.run([str(java), '-cp', temp + os.pathsep + classpath, 'ai.lmctl.gcpsim.ErrorJsonTest'], check=True)

    subprocess.run([str(java), '-cp', temp + os.pathsep + classpath, 'ai.lmctl.gcpsim.PermissionFilterTest'], check=True)
