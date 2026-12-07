"""Contract for the pr design spec, docs/design/pr.md: the points that the 0.8.0 fix wave settled."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "design" / "pr.md"


def subsection(text, number):
    """The body of `### <number> ...`, up to the next heading, with whitespace folded."""
    body = re.split(r"(?m)^### " + re.escape(number) + r" .*$", text, maxsplit=1)[1]
    return " ".join(re.split(r"(?m)^#{2,3} ", body, maxsplit=1)[0].split())


class PrDesign(unittest.TestCase):
    def setUp(self):
        self.text = DOC.read_text(encoding="utf-8")

    def test_state_on_disk(self):
        body = subsection(self.text, "5.2")
        for needle in (
            "The state dir is `${user_config.data_dir}/pr/<owner>/<repo>/<number>/`",
            "`origin_session`",
            "`held.json`: the points that hold approval and are not posted",
            "`payload.json`",
            "`round-<n>.review.json`",
            "`watch.json`",
            "the reply files",
            "Each write of a JSON state file by the script is a rename of a temp file. `events.log` is appended. "
            "The skill writes `held.json` and `payload.json` itself, and a `held.json` that cannot be read holds "
            "approval.",
            'or "do not approve before Friday"). The session that drives stores an instruction given with the '
            'command as soon as it drives the review and the state exists. A message that says only "post all" is not a decision. The decisions are read at a '
            "resume and before each approval, and a decision that forbids approval holds it.",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, body)
        self.assertNotIn("<owner>-<repo>-<number>", self.text)
        self.assertNotIn("Each write is a rename of a temp file.", body)

    def test_round_1_holds_for_what_it_does_not_post(self):
        self.assertIn("A blocker or a suggestion that is not posted because the PR already holds it, and an "
                      "unverified blocker, still give `COMMENT`, never `APPROVE`.", subsection(self.text, "5.3"))

    def test_later_round(self):
        body = subsection(self.text, "5.5")
        self.assertIn("A delta of more than 2000 lines is sampled, and from then on the review does not approve.",
                      body)
        self.assertIn("After the owner accepts an escalated thread, a whole later round runs before any approval.",
                      body)

    def test_resume(self):
        body = subsection(self.text, "5.7")
        self.assertIn('"Catch up" is one later round after one `watch --once`. A state with no review recorded as '
                      "posted runs round 1 again, and the post adopts a review that an earlier run sent.", body)
        self.assertIn("A resumed session reads this file and not the round 1 steps, except when no review is "
                      "recorded as posted: then it runs round 1 again (5.7).", subsection(self.text, "5.10"))

    def test_reaching_the_owner(self):
        body = subsection(self.text, "5.9")
        self.assertIn("`origin_session` is the session that the owner started. `set --origin` sets it when the "
                      "owner resumes a review in a session. Round 1 and a failed relay reach the owner the same way.",
                      body)

    def test_no_em_dash(self):
        self.assertNotIn(chr(0x2014), self.text)


if __name__ == "__main__":
    unittest.main()
