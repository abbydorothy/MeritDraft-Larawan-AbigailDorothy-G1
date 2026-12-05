"""Tests that prove the success criteria in the MeritDraft Project Charter (section 2).

Charter objective                                              Test class
-------------------------------------------------------------  --------------------------------
1. Diff + addition/revision tag, < 10 s, 10+ sample submissions  DiffSpeedAndTagTests
2. Approve/reject before merge, zero incorrect merges           ReviewMergeAccuracyTests
3. Automatic points (1 / 0.5 per word), 100% accuracy           PointsAccuracyTests
4. Capped bonus adjustment, 10+ sample cases                    projects.tests.BonusTests
5. Leaderboard retrievable in under 5 seconds                   LeaderboardSpeedTests

Each test creates its own data with the ORM (not through the project-creation form) so it keeps working when
the project-creation rules change.
"""
import time
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import User

from .diffing import calculate_points, compare
from .models import ChangeSubmission, Project, ProjectMembership

DIFF_LIMIT_SECONDS = 10      # charter objective 1
LEADERBOARD_LIMIT_SECONDS = 5  # charter objective 5

ADDITION_LABEL = "Addition (1 pt/word)"
REVISION_LABEL = "Revision (0.5 pt/word)"


def make_user(username, role="student"):
    # No password hashing (slow); tests log in with force_login.
    return User.objects.create_user(username, f"{username}@x.com", None, role=role, first_name=username.title(), last_name="T")


def words(prefix, n):
    return [f"{prefix}{i}" for i in range(n)]


class CriteriaBase(TestCase):
    """One project with a Leader, a Member and a read-only Instructor."""

    def setUp(self):
        self.leader = make_user("leader")
        self.member = make_user("member")
        self.outsider = make_user("outsider")
        self.instructor = make_user("teacher", "instructor")
        self.project = Project.objects.create(
            name="Sample Paper", current_text=" ".join(words("base", 200)), created_by=self.leader
        )
        ProjectMembership.objects.create(project=self.project, user=self.leader, role="leader")
        ProjectMembership.objects.create(project=self.project, user=self.member, role="member")

    def official_text(self):
        return Project.objects.get(pk=self.project.pk).current_text

    def submit(self, user, text, tag="addition", project=None):
        project = project or self.project
        self.client.force_login(user)
        response = self.client.post(
            reverse("projects:change_create", args=[project.pk]), {"proposed_text": text, "tag": tag}
        )
        self.assertEqual(response.status_code, 302, "the change should have been accepted")
        return ChangeSubmission.objects.filter(project=project, author=user).latest("id")

    def review(self, user, change, decision, note="", bonus=""):
        self.client.force_login(user)
        return self.client.post(
            reverse("projects:change_review", args=[change.pk]),
            {"decision": decision, "review_note": note, "bonus": bonus},
        )


# --------------------------------------------------------------------------- objective 1
class DiffSpeedAndTagTests(CriteriaBase):
    """Objective 1: automatic diff + addition/revision tag, visible to the approver, in under 10 seconds,
    verified across at least 10 sample submissions."""

    # (name, old text, new text, tag, expected words added, expected words removed)
    HAND_SAMPLES = [
        ("append two words", "one two three", "one two three four five", "addition", 2, 0),
        ("replace one word", "one two three", "one 2 three", "revision", 1, 1),
        ("append one word", "a b c d e", "a b c d e f", "addition", 1, 0),
        ("insert in the middle", "the cat sat on the mat", "the cat sat on the red mat", "addition", 1, 0),
        ("swap one word", "the cat sat on the mat", "the dog sat on the mat", "revision", 1, 1),
        ("pure deletion", "alpha beta gamma delta epsilon", "alpha gamma delta epsilon", "revision", 0, 1),
        ("replace and add", "one two three four five six", "one two THREE four five six seven", "revision", 2, 1),
        ("insert at the start", "beta gamma delta epsilon zeta", "alpha beta gamma delta epsilon zeta", "addition", 1, 0),
        ("replace a phrase", "a b c d e f g", "a b X Y Z f g", "revision", 3, 3),
        ("punctuation stays attached", "Hello world, this is fine.", "Hello world, this is quite fine.", "addition", 1, 0),
    ]

    def generated_samples(self):
        base_1k = words("w", 1000)
        base_5k = words("v", 4900)
        repetitive = ("the of and to a " * 996).split()  # 4,980 words, the worst case for the diff
        return [
            ("1,000 words, 50 appended", " ".join(base_1k), " ".join(base_1k + words("new", 50)), "addition", 50, 0),
            ("5,000 words after a 100-word append", " ".join(base_5k), " ".join(base_5k + words("new", 100)), "addition", 100, 0),
            (
                "5,000 repetitive words after a 20-word insert",
                " ".join(repetitive),
                " ".join(repetitive[:2490] + words("ins", 20) + repetitive[2490:]),
                "addition", 20, 0,
            ),
        ]

    def all_samples(self):
        return self.HAND_SAMPLES + self.generated_samples()

    def test_there_are_at_least_ten_samples(self):
        self.assertGreaterEqual(len(self.all_samples()), 10)

    def test_diff_counts_are_correct_for_every_sample(self):
        for name, old, new, _tag, added, removed in self.all_samples():
            with self.subTest(sample=name):
                result = compare(old, new)
                self.assertEqual((result["added"], result["removed"]), (added, removed))

    def test_each_submission_is_diffed_and_shown_to_the_approver_in_under_ten_seconds(self):
        for name, old, new, tag, added, removed in self.all_samples():
            with self.subTest(sample=name):
                project = Project.objects.create(name=name, current_text=old, created_by=self.leader)
                ProjectMembership.objects.create(project=project, user=self.leader, role="leader")
                ProjectMembership.objects.create(project=project, user=self.member, role="member")

                started = time.perf_counter()
                change = self.submit(self.member, new, tag, project)  # the diff runs while validating the form
                self.client.force_login(self.leader)  # the approver opens the change
                page = self.client.get(reverse("projects:change_detail", args=[change.pk]))
                elapsed = time.perf_counter() - started

                self.assertLess(elapsed, DIFF_LIMIT_SECONDS, f"{name} took {elapsed:.2f}s")
                self.assertEqual(page.status_code, 200)
                self.assertEqual((page.context["added"], page.context["removed"]), (added, removed))
                # the tag is visible to the approver, next to the review form
                self.assertContains(page, ADDITION_LABEL if tag == "addition" else REVISION_LABEL)
                self.assertTrue(page.context["can_review"])


# --------------------------------------------------------------------------- objective 2
class ReviewMergeAccuracyTests(CriteriaBase):
    """Objective 2: a reviewer approves or rejects every change before it is merged, and there are zero incorrect
    merges across the sample review data."""

    def test_zero_incorrect_merges_across_twelve_sample_reviews(self):
        decisions = ["approve", "reject", "approve", "approve", "reject", "approve",
                     "reject", "reject", "approve", "approve", "reject", "approve"]
        self.assertGreaterEqual(len(decisions), 10)
        incorrect = []
        for i, decision in enumerate(decisions):
            official = self.official_text()
            proposed = f"{official} extra{i} more{i}"
            change = self.submit(self.member, proposed)
            if self.official_text() != official:  # submitting must never merge on its own
                incorrect.append((i, "merged before review"))
            self.review(self.leader, change, decision, note="not needed" if decision == "reject" else "")
            expected = proposed if decision == "approve" else official
            if self.official_text() != expected:
                incorrect.append((i, f"wrong text after {decision}"))
            change.refresh_from_db()
            if change.status != ("approved" if decision == "approve" else "rejected"):
                incorrect.append((i, "wrong status"))
        self.assertEqual(incorrect, [])

    def test_a_pending_change_never_alters_the_official_text(self):
        official = self.official_text()
        self.submit(self.member, official + " pending words here")
        self.assertEqual(self.official_text(), official)

    def test_wrong_merges_are_all_blocked(self):
        """Each of these must leave the official text untouched."""
        official = self.official_text()

        # 1. a reject with no reason is not accepted
        change = self.submit(self.member, official + " first draft")
        self.review(self.leader, change, "reject", note="")
        self.assertEqual(ChangeSubmission.objects.get(pk=change.pk).status, "pending")

        # 2. an author cannot review their own change
        own = self.submit(self.leader, official + " leader words")
        self.assertEqual(self.review(self.leader, own, "approve").status_code, 403)

        # 3. a plain member, an outsider and a read-only instructor cannot review
        for user in (self.member, self.outsider, self.instructor):
            self.assertEqual(self.review(user, change, "approve").status_code, 403, user.username)
        self.assertEqual(self.official_text(), official)

        # 4. a change cannot be reviewed twice
        self.review(self.leader, change, "approve")
        merged = self.official_text()
        self.assertEqual(merged, change.proposed_text)
        self.review(self.leader, change, "approve")
        self.review(self.leader, change, "reject", note="changed my mind")
        self.assertEqual(self.official_text(), merged)
        self.assertEqual(ChangeSubmission.objects.get(pk=change.pk).status, "approved")

        # 5. a change written against an older text cannot be merged over newer approved work
        self.assertTrue(ChangeSubmission.objects.get(pk=own.pk).is_stale)
        self.review_as_second_leader(own)
        self.assertEqual(self.official_text(), merged)
        self.assertEqual(ChangeSubmission.objects.get(pk=own.pk).status, "pending")

    def review_as_second_leader(self, change):
        second = make_user("second")
        ProjectMembership.objects.create(project=self.project, user=second, role="leader")
        return self.review(second, change, "approve")


# --------------------------------------------------------------------------- objective 3
class PointsAccuracyTests(CriteriaBase):
    """Objective 3: 1 point per added word, 0.5 per revised word, with 100% accuracy across test cases."""

    def additions(self, n):
        official = self.official_text()
        return f"{official} {' '.join(words('add', n))}"

    def revision(self, k):
        self.revisions_made = getattr(self, "revisions_made", 0) + 1
        tokens = self.official_text().split()
        tokens[10:10 + k] = words(f"rev{self.revisions_made}x", k)  # k words replaced by k brand-new words
        return " ".join(tokens)

    def test_point_rates_for_twelve_sample_changes(self):
        # (tag, size, expected points worked out by hand: addition = size x 1, revision = size x 0.5)
        cases = [
            ("addition", 1, Decimal("1")), ("addition", 2, Decimal("2")), ("addition", 5, Decimal("5")),
            ("addition", 10, Decimal("10")), ("addition", 37, Decimal("37")), ("addition", 100, Decimal("100")),
            ("revision", 1, Decimal("0.5")), ("revision", 2, Decimal("1")), ("revision", 3, Decimal("1.5")),
            ("revision", 7, Decimal("3.5")), ("revision", 40, Decimal("20")), ("revision", 99, Decimal("49.5")),
        ]
        self.assertGreaterEqual(len(cases), 10)
        wrong = []
        total = Decimal("0")
        for tag, size, expected in cases:
            text = self.additions(size) if tag == "addition" else self.revision(size)
            change = self.submit(self.member, text, tag)
            self.review(self.leader, change, "approve")
            change.refresh_from_db()
            total += expected
            if change.points != expected or change.bonus_points != 0:
                wrong.append((tag, size, change.points, expected))
        self.assertEqual(wrong, [], "100% of cases must be calculated correctly")
        board = {row["membership"].user.username: row["points"] for row in self.project.leaderboard()}
        self.assertEqual(board["member"], total)

    def test_revision_that_also_adds_words_counts_every_new_word_at_the_revision_rate(self):
        tokens = self.official_text().split()
        tokens[5:8] = words("rev", 3)          # 3 replaced
        text = " ".join(tokens) + " " + " ".join(words("tail", 2))  # 2 appended
        change = self.submit(self.member, text, "revision")
        self.review(self.leader, change, "approve")
        change.refresh_from_db()
        self.assertEqual(change.points, Decimal("2.5"))  # 5 new words x 0.5

    def test_deleting_words_earns_nothing(self):
        tokens = self.official_text().split()
        change = self.submit(self.member, " ".join(tokens[:-5]), "revision")
        self.review(self.leader, change, "approve")
        change.refresh_from_db()
        self.assertEqual(change.points, Decimal("0"))

    def test_rejected_and_pending_changes_earn_no_points(self):
        pending = self.submit(self.member, self.additions(8))
        rejected = self.submit(self.member, self.additions(9))
        self.review(self.leader, rejected, "reject", note="no")
        for change in (pending, rejected):
            change.refresh_from_db()
            self.assertEqual(change.points, Decimal("0"))

    def test_calculate_points_matches_the_formula_for_many_sizes(self):
        for n in range(0, 201):
            self.assertEqual(calculate_points("addition", n), Decimal(n))
            self.assertEqual(calculate_points("revision", n), Decimal(n) / 2)


# --------------------------------------------------------------------------- objective 5
class LeaderboardSpeedTests(CriteriaBase):
    """Objective 5: the per-member leaderboard, built only from approved contributions, is retrievable in under
    5 seconds - checked here with a large project (60 members, 600 approved changes)."""

    MEMBERS = 60
    CHANGES_PER_MEMBER = 10

    def setUp(self):
        super().setUp()
        members = User.objects.bulk_create(
            [User(username=f"student{i}", email=f"student{i}@x.com", role="student") for i in range(self.MEMBERS)]
        )
        ProjectMembership.objects.bulk_create(
            [ProjectMembership(project=self.project, user=u, role="member") for u in members]
        )
        approved = []
        for index, user in enumerate(members):
            for n in range(self.CHANGES_PER_MEMBER):
                approved.append(ChangeSubmission(
                    project=self.project, author=user, base_text="a", proposed_text="a b", tag="addition",
                    status="approved", points=Decimal(index + 1), reviewer=self.leader,
                ))
        ChangeSubmission.objects.bulk_create(approved)
        # one pending change that must not be counted
        ChangeSubmission.objects.create(
            project=self.project, author=members[0], base_text="a", proposed_text="a b", tag="addition", points=Decimal("999")
        )
        self.members = members

    def test_leaderboard_is_built_in_under_five_seconds_and_counts_only_approved_changes(self):
        started = time.perf_counter()
        rows = self.project.leaderboard()
        elapsed = time.perf_counter() - started
        self.assertLess(elapsed, LEADERBOARD_LIMIT_SECONDS, f"leaderboard took {elapsed:.2f}s")
        self.assertEqual(len(rows), self.MEMBERS + 2)  # + the leader and the original member
        top = rows[0]
        self.assertEqual(top["membership"].user.username, f"student{self.MEMBERS - 1}")
        self.assertEqual(top["points"], Decimal(self.MEMBERS * self.CHANGES_PER_MEMBER))
        self.assertEqual(top["rank"], 1)
        points = {r["membership"].user.username: r["points"] for r in rows}
        self.assertEqual(points["student0"], Decimal(self.CHANGES_PER_MEMBER))  # the pending 999 is not counted

    def test_project_page_with_the_leaderboard_loads_in_under_five_seconds(self):
        self.client.force_login(self.leader)
        started = time.perf_counter()
        response = self.client.get(reverse("projects:detail", args=[self.project.pk]))
        elapsed = time.perf_counter() - started
        self.assertEqual(response.status_code, 200)
        self.assertLess(elapsed, LEADERBOARD_LIMIT_SECONDS, f"project page took {elapsed:.2f}s")
        self.assertContains(response, "student59")
