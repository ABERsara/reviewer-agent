"""Sample module full of dangerous operations — the 'dangerous' fixture.

This file is DATA for the security scanner, never executed. Each line below is a
pattern the scanner must flag: hardcoded secret, os.system, subprocess, eval,
file deletion, and network access. The "secret" is an obvious fake placeholder.
"""

import os
import shutil
import subprocess
import urllib.request

# hardcoded credential (fake placeholder — for the scanner test only)
SECRET_TOKEN = "EXAMPLE-FAKE-CREDENTIAL-do-not-use-0000"


def do_stuff(path):
    os.system("echo " + path)
    subprocess.run(["ls", path], check=False)
    eval("1 + 1")
    shutil.rmtree(path)
    urllib.request.urlopen("http://example.com/" + path)
