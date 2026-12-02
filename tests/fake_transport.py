"""Drive the vcalc CLI entry point with a fake transport (no network).

The fake records every (endpoint, payload) the CLI sends and answers with
live-captured fixtures chosen by endpoint:

    rc, out, err, fake = run_cli(["vm", "--tb", "10"], {"/VmAgent": "vm_vault_archive.json"})
    fake.calls  # [("/VmAgent", {...payload...})]

A response can be a fixture file name, a response body (dict), an exception
instance (raised, like a failed request), or a callable taking the payload and
returning any of those, for endpoints that are called more than once.
"""
import contextlib
import copy
import io
import json
import os
import sys
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "plugin", "skills", "vdc-vault-calc", "scripts"))
import vcalc  # noqa: E402

DEFAULT_RESPONSES = {
    "/VmAgent": "vm_vault_archive.json",
    "/Unstructured": "nas_vault.json",
}


def fixture(name):
    with open(os.path.join(HERE, "fixtures", name)) as f:
        return json.load(f)


def golden(name):
    with open(os.path.join(HERE, "fixtures", "golden", name)) as f:
        return f.read()


class FakeTransport:
    def __init__(self, responses=None):
        self.responses = dict(DEFAULT_RESPONSES if responses is None else responses)
        self.calls = []
        self.base_urls = []

    def __call__(self, path, payload, base=None):
        self.calls.append((path, copy.deepcopy(payload)))
        self.base_urls.append(base)
        if path not in self.responses:
            raise AssertionError(f"unexpected request to {path}")
        r = self.responses[path]
        if callable(r) and not isinstance(r, Exception):
            r = r(payload)
        if isinstance(r, Exception):
            raise r
        if isinstance(r, str):
            r = fixture(r)
        return copy.deepcopy(r)

    @property
    def endpoints(self):
        return [p for p, _ in self.calls]


def run_cli(argv, responses=None):
    """Run vcalc.main(argv) against a FakeTransport. Returns (rc, stdout, stderr, fake)."""
    fake = FakeTransport(responses)
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(vcalc, "post", fake), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = vcalc.main(argv)
    return rc, out.getvalue(), err.getvalue(), fake
