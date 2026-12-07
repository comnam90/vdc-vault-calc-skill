"""The docs travel together: SCHEMA, SKILL.md and reference.md agree with the parser
and the copy tables, so a reviewer doesn't have to grep for drift by hand."""
import argparse
import os
import re
import unittest

from fake_transport import vcalc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_DIR = os.path.join(ROOT, "plugin", "skills", "vdc-vault-calc")
CONTRIBUTOR_FLAGS = {"--base-url"}  # documented in CLAUDE.md, not for skill users


def read(name):
    with open(os.path.join(SKILL_DIR, name), encoding="utf-8") as f:
        return f.read()


def documented_flags():
    """Every --flag the parser offers a user, across all subcommands."""
    sub = next(a for a in vcalc.parser()._actions if isinstance(a, argparse._SubParsersAction))
    return {o for p in sub.choices.values() for a in p._actions if a.help != argparse.SUPPRESS
            for o in a.option_strings if o.startswith("--") and o != "--help"} - CONTRIBUTOR_FLAGS


def flag(key):
    return key.replace("_", "-")


INHERITED = [flag(k) for k in dict.fromkeys(vcalc.COPY_INHERITS["vm"] + vcalc.COPY_INHERITS["nas"])]
NAS_ONLY = [flag(k) for k in vcalc.COPY_INHERITS["nas"] if k not in vcalc.COPY_INHERITS["vm"]]
# Spec keys a copy sets for itself: an inherited list naming one of them is wrong.
NOT_INHERITED = [k for k in {**vcalc.POLICY_KEYS, **vcalc.ARCHIVE_KEYS} if flag(k) not in INHERITED]
# SKILL.md names inherited settings in prose.
SKILL_NAMES = {"tb": "size", "forecast-years": "forecast", "migrated-years": "migrated years"}


def words(text):
    return set(re.findall(r"[a-z][a-z-]*", text))


def names(text, name):
    """name as a whole word or flag: --archive is not found in --archive-days."""
    return re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text)


class TestFlagsDocumented(unittest.TestCase):
    def test_every_flag_is_in_the_schema(self):
        self.assertEqual({f for f in documented_flags() if not names(vcalc.SCHEMA, f)}, set())

    def test_every_flag_is_in_the_reference(self):
        ref = read("reference.md")
        self.assertEqual({f for f in documented_flags() if not names(ref, f)}, set())


class TestCopyInheritance(unittest.TestCase):
    """Each doc's inherited list names exactly COPY_INHERITS, with nas's extra keys after "nas also"."""

    def check(self, text, name=lambda key: key, inherited=INHERITED):
        m = re.search(r"nas`? also", text)
        before, nas_part = (text[:m.start()], text[m.end():]) if m else (text, "")
        for key in inherited:
            with self.subTest(key=key):
                self.assertTrue(names(text, name(key)), f"{key} not in: {text}")
        for key in NAS_ONLY:
            with self.subTest(nas_only=key):
                self.assertTrue(names(nas_part, name(key)), f"{key} not after 'nas also'")
                self.assertNotIn(key, words(before))
        return text

    def test_schema(self):
        text = vcalc.SCHEMA.split("Inherited from the source:")[1].split("Omitted keys")[0]
        self.check(text)
        self.assertEqual(words(text) & set(NOT_INHERITED), set())

    def test_reference(self):
        ref = read("reference.md")
        line = re.search(r"^- \*\*Inherited from the source.*$", ref, re.M).group(0)
        # reduction is inherited unless the spec sets it, so it has its own bullet
        self.check(line, lambda key: f"--{key}", [k for k in INHERITED if k != "reduction"])
        self.assertRegex(ref, r"\*\*Compression:\*\* `reduction` is inherited unless the spec sets it")
        self.assertEqual({k for k in NOT_INHERITED if f"`--{flag(k)}`" in line}, set())

    def test_skill(self):
        line = re.search(r"^- \*\*Inherited:\*\*.*$", read("SKILL.md"), re.M).group(0)
        self.check(line, lambda key: SKILL_NAMES.get(key, key))


if __name__ == "__main__":
    unittest.main()
