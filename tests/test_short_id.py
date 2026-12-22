"""A printed commit id must mean that commit and nothing else when it is pasted."""
import helpers
from gitsos.repo import Repo


class ShortId(helpers.SandboxCase):
    def test_tag_named_like_the_short_id_cannot_redirect_the_command(self):
        repo = self.make("reset-hard")
        lost = Repo(repo).lost_tips()[0]["sha"]
        other = self.g(repo, "rev-parse", "HEAD~1")
        self.g(repo, "tag", lost[:7], other)      # e.g. arrived with a pull
        self.assertEqual(self.g(repo, "rev-parse", lost[:7]), other)  # git prefers the tag

        f = self.get(repo, "lost-commits")
        hard = next(o for o in f.options if o.key == "reset-to").steps[0].cmd
        self.assertEqual(self.g(repo, "rev-parse", hard.split()[-1]), lost)
        self.run_option(repo, f, "rescue")
        name = self.g(repo, "branch", "--list", "rescued-*").split()[-1]
        self.assertEqual(self.g(repo, "rev-parse", name), lost)

    def test_undo_amend_is_not_redirected(self):
        repo = self.make("amended")
        before = Repo(repo).reflog[1].sha
        self.g(repo, "tag", before[:7], "HEAD~1")
        cmd = self.get(repo, "last-action").options[0].steps[0].cmd
        self.assertEqual(self.g(repo, "rev-parse", cmd.split()[-1]), before)

    def test_normal_repository_keeps_seven_characters(self):
        repo = self.make("reset-hard")
        r = Repo(repo)
        sha = r.lost_tips()[0]["sha"]
        self.assertEqual(r.short(sha), sha[:7])


if __name__ == "__main__":
    import unittest
    unittest.main()
