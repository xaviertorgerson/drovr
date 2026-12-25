"""The few rules in bin/drovr that have broken more than once, each checked once. Run: python3 -m unittest discover tests

Nothing real is touched: `hc` and `gh` are stand-ins on PATH that answer from a file and write down what they were
asked, drovr's state is a temporary folder, and the one git case builds its own repos there.
A test belongs here if the rule it guards cost someone a message, a merge or their work when it broke. Not for a
fix that the code's shape now makes impossible to undo, and not a second test of something already covered."""
import json, os, subprocess, tempfile, unittest
from pathlib import Path

DROVR = str(Path(__file__).resolve().parent.parent / "bin" / "drovr")
QUESTION = "Do it?\n Enter to confirm"  # a question Claude Code shows in its terminal
# Claude Code's model picker in a terminal too short for its heading and the line naming its keys.
PICKER = ("  Select model\n    ↑ 2 more\n  ❯ 3.  Fable 5.2 ✔           For your\n                              toughest\n"
          "    ↓ 3 more\n\n\n  ◐ Medium effort (default) ←/→ to adjust      ↓\n")
STAND_IN = '''#!/usr/bin/env python3
import json, os, sys, time
w, a = json.load(open(os.environ["WORLD"])), sys.argv[1:]
def note(*what): open(os.environ["ASKED"], "a").write(json.dumps([os.path.basename(sys.argv[0]), *what]) + "\\n")
note(*a)
def say(x): print(x if isinstance(x, str) else json.dumps(x))
if a[0] == "read": say({"text": w["screen"]})
elif a[0] == "get": say({"status": {"state": w["state"]}})
elif a[0] == "ls": say({"terminals": []})
elif a[0] == "exec": open(a[a.index("-o") + 1], "w").write(json.dumps({"ask": "x", "next": "orchestrator", "step": w["step"], "summary": "s", "reviews": [], "ready": False, "prs": []}))
elif a[:2] == ["pr", "view"]:
    if "-q" not in a and "baseRefName,title" not in a: time.sleep(0.3); note("answered", "view")  # the whole pull request: slow, and says when it has answered
    say(w["head"] if ".headRefOid" in a else {"isDraft": False, "statusCheckRollup": w.get("checks", []), "baseRefName": w["base"], "title": " A title ", "state": "OPEN", "headRefOid": w["head"]})
elif a[:2] == ["pr", "diff"]: say("diff --git a/f b/f")
elif ".default_branch" in a: say("main")
elif a[0] == "ls": say({"terminals": []})
elif a[0] == "run":
    if "--session-id" in a:  # Claude Code writes its log at the first message
        log = os.path.join(os.environ["HOME"], ".claude/projects/x", a[a.index("--session-id") + 1] + ".jsonl")
        os.makedirs(os.path.dirname(log), exist_ok=True); open(log, "w").close()
    sys.exit(1) if w.get("down") and w["down"] in " ".join(a) else say({"address": "t9"})
elif a[:2] == ["issue", "list"]: say([{"number": n, "title": f"Thing {n}", "url": f"https://example.test/o/r/issues/{n}"} for n in w["issues"]])
'''
OID = "a" * 40


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.tmp / "bin").mkdir()
        for name in ("hc", "gh", "codex"):
            (self.tmp / "bin" / name).write_text(STAND_IN)
            (self.tmp / "bin" / name).chmod(0o755)
        (self.tmp / "state" / "tasks").mkdir(parents=True)
        self.env = {**os.environ, "PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}", "DROVR_STATE": str(self.tmp / "state"), "DROVR_CONFIG": str(self.tmp / "config"),
                    "WORLD": str(self.tmp / "world.json"), "ASKED": str(self.tmp / "asked.jsonl")}
        self.world()

    def world(self, **k):
        (self.tmp / "world.json").write_text(json.dumps({"screen": "ready", "state": "idle", "head": OID, "base": "main", **k}))

    def task(self, **more):
        (self.tmp / "state" / "tasks" / "a.json").write_text(json.dumps({"id": "a", "name": "a", "agents": [
            {"role": "author", "terminal": "t1", "kind": "claude"}, {"role": "reviewer", "terminal": "t2", "kind": "codex"}], **more}))

    def drovr(self, *args):
        r = subprocess.run([DROVR, *args], env=self.env, capture_output=True, text=True)
        return r.returncode, r.stdout.strip(), r.stderr.strip()

    def asked(self, of, *start):
        """What the stand-in was asked that begins so, each as its list of words."""
        f = self.tmp / "asked.jsonl"
        return [a[1:] for a in map(json.loads, f.read_text().splitlines() if f.exists() else []) if a[0] == of and a[1:1 + len(start)] == list(start)]


class Models(Case):
    def test_claude_refresh_after_upgrade(self):
        self.env = {k: v for k, v in self.env.items() if not k.startswith("CLAUDE_CODE_USE_")}
        self.env["HOME"] = str(self.tmp)
        self.env.pop("CLAUDE_CONFIG_DIR", None)
        folder = self.tmp / ".claude/cache/model-catalog"
        folder.mkdir(parents=True)
        account = folder / "account-cc.json"
        old = {"fetchedAt": 10, "staleAt": 20, "catalog": {"config": {"models": [{"id": "old"}]}}}
        account.write_text(json.dumps(old))

        def choices():
            code, out, err = self.drovr("models", "--json")
            self.assertEqual(code, 0, err)
            return [m["id"] for m in json.loads(out)["claude"]]

        self.assertEqual(choices(), ["old"])
        config = {"id": "cc", "models": [{"id": "new", "offered_on": ["first_party"]},
                                         {"id": "invoke", "offered_on": ["bedrock"]},
                                         {"id": "mantle", "offered_on": ["mantle"]},
                                         {"id": "shared", "offered_on": ["bedrock", "mantle"]}]}
        published = {"fetchedAt": 30, "document": {"surfaces": {"cc": {"model_selector_config": [config]}}}}
        (folder / "published-source.json").write_text(json.dumps(published))
        self.assertEqual(choices(), ["new"])
        account.write_text(json.dumps({**old, "staleAt": 4102444800000}))
        self.assertEqual(choices(), ["old"])
        account.unlink()
        self.assertEqual(choices(), ["new"])
        settings = self.tmp / ".claude/settings.json"
        settings.write_text(json.dumps({"env": {"CLAUDE_CODE_USE_BEDROCK": "1"}}))
        self.assertEqual(choices(), ["invoke", "shared"])
        self.env["CLAUDE_CODE_USE_MANTLE"] = "1"
        self.assertEqual(choices(), ["invoke", "mantle", "shared"])
        settings.write_text(json.dumps({"env": {"CLAUDE_CODE_USE_MANTLE": ""}}))
        self.assertEqual(choices(), ["new"])


class Type(Case):
    """drovr type: the one way a person's message reaches an agent's terminal."""

    def setUp(self):
        super().setUp()
        self.task()

    def test_typed_as_written(self):
        text = '-n two\nlines "quoted" $HOME'
        self.assertEqual(self.drovr("type", "t1", "--", text)[0], 0)
        self.assertEqual(self.asked("hc", "send"), [["send", "t1", "--", text]])

    def test_a_claude_question_refuses_and_types_nothing(self):
        self.world(screen=QUESTION)
        code, _, err = self.drovr("type", "t1", "--", "hello")
        self.assertEqual((code, self.asked("hc", "send")), (2, []), err)

    def test_the_same_words_on_a_codex_screen_are_not_a_question(self):
        self.world(screen=QUESTION)
        self.assertEqual(self.drovr("type", "t2", "--", "hello")[0], 0)
        self.assertEqual(len(self.asked("hc", "send")), 1)

    def test_a_terminal_drovr_does_not_know_is_checked_as_claude(self):
        self.world(screen=QUESTION)
        self.assertEqual((self.drovr("type", "t9", "--", "hello")[0], self.asked("hc", "send")), (2, []))

    def test_a_model_picker_in_a_short_terminal_refuses(self):
        self.world(screen=PICKER)
        self.assertEqual((self.drovr("type", "t1", "--", "hello")[0], self.asked("hc", "send")), (2, []))

    def test_an_agent_asking_permission_refuses_in_plain_words(self):
        self.world(state="blocked")
        code, _, err = self.drovr("type", "t2", "--", "hello")
        self.assertEqual((code, err, self.asked("hc", "send")), (2, "drovr: it is asking something; answer that first", []))


class PullRequest(Case):
    """drovr pr: what a person does to a pull request from the panel or the phone page."""
    URL = "https://example.test/o/r/pull/7"

    def test_approve_is_of_the_commit_shown_and_refused_once_it_has_moved(self):
        self.assertEqual(self.drovr("pr", self.URL, "approve", "--oid", OID)[0], 0)
        self.assertIn(f"commit_id={OID}", self.asked("gh", "api")[-1])
        self.world(head="b" * 40)
        before = len(self.asked("gh", "api"))
        self.assertEqual(self.drovr("pr", self.URL, "approve", "--oid", OID)[0], 1)
        self.assertEqual(len(self.asked("gh", "api")), before)

    def test_update_branch_needs_the_commit_shown(self):
        self.assertEqual((self.drovr("pr", self.URL, "update")[0], self.asked("gh", "api")), (1, []))
        self.assertEqual(self.drovr("pr", self.URL, "update", "--oid", OID)[0], 0)
        self.assertIn(f"expected_head_sha={OID}", self.asked("gh", "api")[-1])

    def test_merge_is_a_squash_with_the_title_and_no_body_and_bypasses_only_when_told(self):
        self.assertEqual(self.drovr("pr", self.URL, "merge")[0], 0)
        self.assertEqual(self.asked("gh", "pr", "merge")[-1], ["pr", "merge", self.URL, "--squash", "--subject", "A title", "--body", ""])
        self.drovr("pr", self.URL, "merge", "--admin")
        self.assertEqual(self.asked("gh", "pr", "merge")[-1][-1], "--admin")
        self.drovr("pr", self.URL, "auto", "--admin")
        self.assertEqual(self.asked("gh", "pr", "merge")[-1][-1], "--auto")

    def test_the_orchestrator_cannot_merge_or_approve_this_way(self):
        self.env["DROVR_FROM"] = "orchestrator"
        for do in (["merge"], ["merge", "--admin"], ["auto"], ["approve", "--oid", OID]):
            self.assertEqual(self.drovr("pr", self.URL, *do)[0], 1)
        self.assertEqual(self.asked("gh"), [])

    def test_a_stacked_pull_request_is_not_merged(self):
        self.world(base="feature")
        self.assertEqual((self.drovr("pr", self.URL, "merge")[0], self.asked("gh", "pr", "merge")), (1, []))

    def test_the_diff_is_fetched_only_after_the_commit_it_is_at_is_known(self):
        self.assertEqual(self.drovr("pr", self.URL)[0], 0)
        # The stand-in answers the pull request slowly: a diff asked for beside it would be asked for before that answer.
        order = [a[:2] for a in self.asked("gh")]
        self.assertLess(order.index(["answered", "view"]), order.index(["pr", "diff"]))


class AgentMerge(Case):
    """drovr merge: the orchestrator's own merge, held to what the guidance tells it."""
    URL = "https://example.test/o/r/pull/7"

    def merge(self, review="passed", allow=("merge", "review"), **world):
        self.world(**world)
        self.task(repo="/", worktree="/", allow=list(allow), prs=[{"url": self.URL, "number": 7, "review": review, "state": "open", "head": "x", "base": "main", "checks": "", "conflicts": False}])
        before = len(self.asked("gh", "pr", "merge"))
        code, _, err = self.drovr("merge", "a", "7")
        merged = self.asked("gh", "pr", "merge")[before:]
        self.assertEqual(code == 0, bool(merged), err)
        return merged

    def test_only_what_passed_its_review_and_only_onto_the_default_branch(self):
        self.assertEqual(self.merge(), [["pr", "merge", self.URL, "--squash", "--match-head-commit", OID, "--subject", "A title", "--body", ""]])
        self.assertEqual(self.merge(review="changes"), [])
        self.assertEqual(self.merge(review="changes", allow=["merge"]), [])
        self.assertEqual(self.merge(review=""), [])
        self.assertEqual(len(self.merge(review="", allow=["merge"])), 1)  # no review asked for on this task
        self.assertEqual(self.merge(base="feature"), [])
        self.assertEqual(self.merge(checks=[{"conclusion": "FAILURE"}]), [])


class Close(Case):
    """drovr close --check: what closing a task would lose, in a real worktree with a submodule."""

    def git(self, *args, cwd):
        subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True, capture_output=True)

    def setUp(self):
        super().setUp()
        t = self.tmp
        (t / "gitconfig").write_text('[protocol "file"]\n\tallow = always\n[init]\n\tdefaultBranch = main\n[commit]\n\tgpgsign = false\n'
                                     "[user]\n\tname = t\n\temail = t@example.test\n[advice]\n\tdetachedHead = false\n")
        self.env["GIT_CONFIG_GLOBAL"] = str(t / "gitconfig")
        # A submodule's repo with a commit on a side branch, which the main repo pins: on none of the branches a
        # shallow clone of it fetches.
        self.git("init", "--bare", "sub.git", cwd=t)
        self.git("clone", "sub.git", "subsrc", cwd=t)
        for n in "12":
            (t / "subsrc" / "f").write_text(n)
            self.git("add", "f", cwd=t / "subsrc"); self.git("commit", "-m", n, cwd=t / "subsrc")
        self.git("push", "origin", "HEAD:main", cwd=t / "subsrc")
        (t / "subsrc" / "g").write_text("side")
        self.git("add", "g", cwd=t / "subsrc"); self.git("commit", "-m", "side", cwd=t / "subsrc")
        self.git("push", "origin", "HEAD:side", cwd=t / "subsrc")
        self.git("init", "--bare", "top.git", cwd=t)
        self.git("clone", "top.git", "topsrc", cwd=t)
        self.git("submodule", "add", "-b", "side", f"file://{t}/sub.git", "sub", cwd=t / "topsrc")
        self.git("commit", "-m", "top", cwd=t / "topsrc"); self.git("push", "origin", "HEAD:main", cwd=t / "topsrc")
        self.git("clone", "top.git", "repo", cwd=t)
        self.git("worktree", "add", "../wt", "-b", "task", cwd=t / "repo")
        self.git("submodule", "update", "--init", "--depth", "1", cwd=t / "wt")
        self.task(repo=str(t / "repo"), worktree=str(t / "wt"))
        self.sub = t / "wt" / "sub"

    def lost(self):
        return self.drovr("close", "a", "--check")[1]

    def test_what_would_be_lost(self):
        on_a_branch = subprocess.run(["git", "branch", "-r", "--contains", "HEAD"], cwd=self.sub, capture_output=True, text=True).stdout.strip()
        self.assertEqual(on_a_branch, "", "the fixture: the pinned commit should be on no branch the clone fetched")
        self.assertEqual(self.lost(), "", "an untouched submodule holds nothing of its own")
        (self.sub / "h").write_text("new")
        self.git("add", "h", cwd=self.sub); self.git("commit", "-m", "local", cwd=self.sub)
        self.assertEqual(self.lost(), "commits not pushed in sub")
        (self.sub / "f").write_text("edited")
        (self.tmp / "wt" / "new-file").write_text("x")
        self.assertEqual(self.lost().split("\n"), ["commits not pushed in sub", "uncommitted changes", "uncommitted changes in sub"])


class NoTask(Case):
    """A name no task has: the error carries the way on, for an agent holding a name from earlier."""

    def test_the_error_lists_the_tasks_and_says_when_the_name_was_closed(self):
        self.task()
        code, _, err = self.drovr("show", "gone")
        self.assertEqual((code, err), (1, "drovr: no task 'gone'\nThe tasks here: a"))
        self.task(adopted=True, agents=[])
        self.assertEqual(self.drovr("close", "a")[0], 0)
        self.assertRegex(self.drovr("flag", "a", "x")[2], r"^drovr: no task 'a' \(closed 20\S+Z\)\nThe tasks here: none$")
        (self.tmp / "state" / "closed.json").write_text("[1]")  # damaged: still an answer, and closing still works
        self.assertEqual(self.drovr("show", "a")[2], "drovr: no task 'a'\nThe tasks here: none")
        self.task(adopted=True, agents=[])
        self.assertEqual(self.drovr("close", "a")[0], 0)


class New(Case):
    """drovr new and drovr issues, in a real repo."""

    def setUp(self):
        super().setUp()
        t, self.env["HOME"] = self.tmp, str(self.tmp)
        self.env["DROVR_WORKTREES"] = str(t / "wt")
        (t / ".claude.json").write_text("{}")
        self.env["GIT_CONFIG_GLOBAL"] = str(t / "gitconfig")
        (t / "gitconfig").write_text("[init]\n\tdefaultBranch = main\n[user]\n\tname = t\n\temail = t@example.test\n")
        git = lambda *args, cwd=t: subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True, capture_output=True, text=True).stdout.strip()
        self.git = git
        git("init", "--bare", "top.git"); git("clone", "top.git", "other")
        git("commit", "--allow-empty", "-m", "one", cwd=t / "other"); git("push", "origin", "HEAD:main", cwd=t / "other")
        git("clone", "top.git", "mine")

    def test_a_task_starts_from_what_was_merged_since_not_from_an_old_checkout(self):
        t, git = self.tmp, self.git
        git("checkout", "-b", "something-else", cwd=t / "mine")
        git("commit", "--allow-empty", "-m", "merged since", cwd=t / "other"); git("push", "origin", "HEAD:main", cwd=t / "other")
        new = lambda name, *more: (self.drovr("new", name, "--repo", str(t / "mine"), "--agent", "claude", *more), git("log", "-1", "--format=%s", cwd=t / "wt/mine" / name))[1]
        self.assertEqual(new("a"), "merged since")
        self.assertEqual(new("b", "--from", "HEAD"), "one")
        self.assertEqual(git("for-each-ref", "--format=%(upstream)", "refs/heads/a", cwd=t / "mine"), "")  # else a bare push goes to main
        git("checkout", "main", cwd=t / "mine")
        self.assertEqual(new("d"), "merged since")  # on the default branch, but behind it
        git("pull", cwd=t / "mine"); git("commit", "--allow-empty", "-m", "mine, not pushed", cwd=t / "mine")
        self.assertEqual(new("e"), "mine, not pushed")
        git("checkout", "-b", "trunk", cwd=t / "other"); git("commit", "--allow-empty", "-m", "on trunk", cwd=t / "other")
        git("push", "origin", "trunk", cwd=t / "other"); git("symbolic-ref", "HEAD", "refs/heads/trunk", cwd=t / "top.git")
        self.assertEqual(new("f"), "on trunk")  # the remote's default branch is another one now
        git("remote", "set-url", "origin", str(t / "gone.git"), cwd=t / "mine")
        self.assertEqual(new("c"), "mine, not pushed")  # nothing to ask: what is checked out

    def test_a_start_that_failed_can_be_tried_again(self):
        new = lambda: self.drovr("new", "a", "--repo", str(self.tmp / "mine"), "--agent", "claude")[0]
        self.world(down="run")
        self.assertEqual(new(), 1)
        self.world()
        self.assertEqual(new(), 0)


    def test_each_labelled_issue_gets_one_task_and_only_so_many_at_once(self):
        tasks = lambda: {t["issue"].split("/")[-1]: t for f in (self.tmp / "state/tasks").glob("*.json") if "issue" in (t := json.loads(f.read_text()))}
        go = lambda: self.drovr("issues", "--repo", str(self.tmp / "mine"), "--agent", "claude", "--max", "2")
        self.drovr("new", "mine", "--repo", str(self.tmp / "mine"), "--agent", "claude")  # not from an issue: takes no place
        self.world(issues=[9, 3, 5], down="issue #3")
        code, _, err = go()
        self.assertEqual((code, sorted(tasks()), "#3: " in err), (1, ["5"], True))  # 3 can't start, and 5 does all the same
        self.world(issues=[9, 3, 5])
        code, out, err = go()
        self.assertEqual((code, sorted(tasks()), out.splitlines()[-1]), (0, ["3", "5"], "1 more waiting: 2 at a time (--max)"), err)
        self.assertEqual(tasks()["3"]["agents"][0]["first_from"], "the orchestrator")
        self.assertIn("gh issue view 3", self.asked("hc", "run")[-1][-1])
        (self.tmp / "state/tasks/3-thing-3.json").unlink()  # closed: its place goes to the next, and it isn't started over
        go()
        self.assertEqual(sorted(tasks()), ["5", "9"])


class Held(Case):
    """A question held for the person: show says so, and continue refuses what carrying on does not answer."""

    def test_show_says_a_task_is_held_and_continue_refuses_ended_agents(self):
        self.task(status={"ask": "Subtle or bold?", "next": "you", "summary": "s", "updated": "t", "flagged": True})
        self.assertIn("drovr continue a", self.drovr("show", "a")[1])
        self.task(status={"ask": "The reviewer ended; decide what next", "next": "you", "summary": "s", "updated": "t", "flagged": True})
        self.assertNotIn("drovr continue", self.drovr("show", "a")[1])
        code, _, err = self.drovr("continue", "a")
        self.assertEqual((code, err), (1, "drovr: nothing to let go of on 'a': its agents ended: resume it, or close it"))
        self.task(status={"ask": "Send it to review", "next": "orchestrator", "summary": "s", "updated": "t"})
        self.assertNotIn("held for the person", self.drovr("show", "a")[1])
        self.assertEqual(self.drovr("continue", "a")[0], 1)


class Switches(Case):
    """Who is next on a task the person briefed themselves: only what they switched on goes on without them."""

    def next(self, step, *allow, state="idle"):
        log = self.tmp / "log.jsonl"
        log.write_text("".join(json.dumps({"timestamp": f"2026-01-01T00:00:0{i}Z", "type": r, "message": {"id": str(i), "role": r, "content": [{"type": "text", "text": t}],
                                           "stop_reason": "end_turn"}}) + "\n" for i, (r, t) in enumerate([("user", "Add it"), ("assistant", "Red or blue?")])))
        self.world(step=step, state=state)
        self.task(repo="/", worktree=str(self.tmp), allow=list(allow))
        t = json.loads((self.tmp / "state/tasks/a.json").read_text())
        t["agents"] = [{**t["agents"][0], "log": str(log), "started": 0}]
        (self.tmp / "state/tasks/a.json").write_text(json.dumps(t))
        code, _, err = self.drovr("status", "a", "--force")
        self.assertEqual((code, err), (0, ""))
        return json.loads((self.tmp / "state/tasks/a.json").read_text())["status"]["next"]

    def test_each_switch_lets_through_its_own_step_only(self):
        for step, switch in (("question", "decide"), ("review", "review")):
            self.assertEqual([self.next(step), self.next(step, switch), self.next(step, "merge")], ["you", "orchestrator", "you"], step)
        self.assertEqual(self.next("other", "decide", "review", "merge"), "you")
        self.assertEqual(self.next("question", "decide", state="blocked"), "you")  # a permission prompt

    def test_the_guidance_follows_the_switch(self):
        always, some = "faces a design choice, that comes to me", "easy to undo, the orchestrator answers it"
        for allow, said, unsaid in (([], always, some), (["decide"], some, always)):
            self.task(repo="/", worktree="/", allow=allow)
            out = self.drovr("guide", "a")[1]
            self.assertIn(said, out)
            self.assertNotIn(unsaid, out)


if __name__ == "__main__":
    unittest.main()
