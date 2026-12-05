from decimal import Decimal

from unittest import mock

from django.core.exceptions import PermissionDenied
from django.db.models import ProtectedError
from django.test import TestCase, override_settings
from django.urls import path, reverse

from accounts.models import User

from .diffing import ADDITION, MAX_BONUS, MAX_WORDS, REVISION, calculate_points, compare
from .models import ChangeSubmission, ClassSection, Project, ProjectMembership

PW = "Pass!12345"
BASE = "The quick brown fox jumps over the lazy dog today"


def mkuser(name, role="student"):
    return User.objects.create_user(name, f"{name}@x.com", PW, role=role, first_name=name.title(), last_name="T")


class DiffTests(TestCase):
    def test_addition_counts_new_words(self):
        r = compare("one two three", "one two three four five")
        self.assertEqual((r["added"], r["removed"]), (2, 0))

    def test_revision_counts_replaced_words(self):
        r = compare("one two three", "one 2 three")
        self.assertEqual((r["added"], r["removed"]), (1, 1))

    def test_no_change(self):
        r = compare("a b c", "a  b   c")
        self.assertEqual((r["added"], r["removed"]), (0, 0))

    def test_points_rates(self):
        self.assertEqual(calculate_points(ADDITION, 10), Decimal("10"))
        self.assertEqual(calculate_points(REVISION, 5), Decimal("2.5"))
        self.assertEqual(calculate_points(REVISION, 1), Decimal("0.5"))


class Base(TestCase):
    def setUp(self):
        self.lead = mkuser("lead")
        self.mem = mkuser("mem")
        self.other = mkuser("other")
        self.inst = mkuser("inst", "instructor")
        self.adm = mkuser("adm", "admin")
        self.section = ClassSection.objects.create(name="IT317 G1", instructor=self.inst)
        self.client.login(username="lead", password=PW)
        self.client.post(reverse("projects:create"), {"class_code": self.section.code, "name": "Paper One", "description": "d", "current_text": BASE})
        self.p = Project.objects.get(name="Paper One")
        self.client.post(reverse("projects:member_add", args=[self.p.pk]), {"username": "mem", "role": "member"})

    def login(self, name):
        self.client.logout()
        self.client.login(username=name, password=PW)

    def submit(self, who, text, tag="addition", project=None):
        self.login(who)
        project = project or self.p
        self.client.post(reverse("projects:change_create", args=[project.pk]), {"proposed_text": text, "tag": tag})
        return ChangeSubmission.objects.filter(project=project, author__username=who).latest("id")

    def review(self, who, change, decision, note=""):
        self.login(who)
        return self.client.post(reverse("projects:change_review", args=[change.pk]), {"decision": decision, "review_note": note})


class ProjectTests(Base):
    def test_creator_becomes_leader_and_data_saved(self):
        m = ProjectMembership.objects.get(project=self.p, user=self.lead)
        self.assertEqual(m.role, "leader")
        self.assertEqual(self.p.created_by, self.lead)

    def test_create_validation(self):
        self.login("lead")
        r = self.client.post(reverse("projects:create"), {"class_code": self.section.code, "name": "ab", "description": "", "current_text": "too short"})
        self.assertContains(r, "at least 3 characters")
        self.assertContains(r, "at least 5 words")
        self.assertEqual(Project.objects.count(), 1)

    def test_only_students_can_create(self):
        for name in ("inst", "adm"):
            self.login(name)
            self.assertEqual(self.client.get(reverse("projects:create")).status_code, 403)

    def test_logged_out_redirected(self):
        self.client.logout()
        for url in (reverse("projects:list"), reverse("projects:detail", args=[self.p.pk]), reverse("projects:create")):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302)
            self.assertIn("/login/", r.url)

    def test_non_member_cannot_view_but_instructor_can(self):
        self.login("other")
        self.assertEqual(self.client.get(reverse("projects:detail", args=[self.p.pk])).status_code, 403)
        self.assertNotContains(self.client.get(reverse("projects:list")), "Paper One")
        for name in ("inst", "adm"):
            self.login(name)
            self.assertContains(self.client.get(reverse("projects:detail", args=[self.p.pk])), "Read-only")
            self.assertContains(self.client.get(reverse("projects:list")), "Paper One")

    def test_edit_and_delete_leader_only(self):
        self.login("mem")
        self.assertEqual(self.client.get(reverse("projects:edit", args=[self.p.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("projects:delete", args=[self.p.pk])).status_code, 403)
        self.login("lead")
        self.client.post(reverse("projects:edit", args=[self.p.pk]), {"name": "Renamed", "description": ""})
        self.p.refresh_from_db()
        self.assertEqual(self.p.name, "Renamed")
        self.assertEqual(self.p.current_text, BASE)
        self.client.post(reverse("projects:delete", args=[self.p.pk]))
        self.assertFalse(Project.objects.exists())


class MemberTests(Base):
    def test_add_validation(self):
        self.login("lead")
        url = reverse("projects:member_add", args=[self.p.pk])
        for username, msg in (("nobody", "No user named"), ("inst", "Only student"), ("mem", "already in")):
            r = self.client.post(url, {"username": username, "role": "member"}, follow=True)
            self.assertContains(r, msg)

    def test_member_cannot_manage_members(self):
        self.login("mem")
        r = self.client.post(reverse("projects:member_add", args=[self.p.pk]), {"username": "other", "role": "member"})
        self.assertEqual(r.status_code, 403)

    def test_last_leader_protected(self):
        self.login("lead")
        lead_m = ProjectMembership.objects.get(project=self.p, user=self.lead)
        r = self.client.post(reverse("projects:member_role", args=[self.p.pk, lead_m.pk]), follow=True)
        self.assertContains(r, "at least one Leader")
        self.client.post(reverse("projects:member_remove", args=[self.p.pk, lead_m.pk]))
        self.assertTrue(ProjectMembership.objects.filter(pk=lead_m.pk).exists())

    def test_promote_and_remove(self):
        self.login("lead")
        mem_m = ProjectMembership.objects.get(project=self.p, user=self.mem)
        self.client.post(reverse("projects:member_role", args=[self.p.pk, mem_m.pk]))
        mem_m.refresh_from_db()
        self.assertEqual(mem_m.role, "leader")
        self.client.post(reverse("projects:member_remove", args=[self.p.pk, mem_m.pk]))
        self.assertFalse(ProjectMembership.objects.filter(pk=mem_m.pk).exists())

    def test_different_roles_in_different_projects(self):
        self.login("mem")
        self.client.post(reverse("projects:create"), {"class_code": self.section.code, "name": "Paper Two", "description": "", "current_text": BASE})
        p2 = Project.objects.get(name="Paper Two")
        roles = dict(ProjectMembership.objects.filter(user=self.mem).values_list("project__name", "role"))
        self.assertEqual(roles, {"Paper One": "member", "Paper Two": "leader"})


class ChangeFlowTests(Base):
    def test_full_flow_approve_merges_and_awards_points(self):
        new_text = BASE + " and then it rested quietly"  # 5 added words
        c = self.submit("mem", new_text, "addition")
        self.assertEqual(c.status, "pending")
        self.assertEqual(c.base_text, BASE)
        r = self.review("lead", c, "approve")
        c.refresh_from_db(); self.p.refresh_from_db()
        self.assertEqual(c.status, "approved")
        self.assertEqual(c.points, Decimal("5.0"))
        self.assertEqual(self.p.current_text, new_text)
        self.assertEqual(c.reviewer, self.lead)

    def test_revision_scores_half_point(self):
        c = self.submit("mem", BASE.replace("quick", "speedy").replace("lazy", "sleepy"), "revision")
        self.review("lead", c, "approve")
        c.refresh_from_db()
        self.assertEqual(c.points, Decimal("1.0"))  # 2 replaced words x 0.5

    def test_reject_requires_reason_and_does_not_merge(self):
        c = self.submit("mem", BASE + " extra words here")
        r = self.review("lead", c, "reject", note="", )
        c.refresh_from_db()
        self.assertEqual(c.status, "pending")
        self.review("lead", c, "reject", note="Not relevant")
        c.refresh_from_db(); self.p.refresh_from_db()
        self.assertEqual((c.status, c.points), ("rejected", Decimal("0")))
        self.assertEqual(self.p.current_text, BASE)

    def test_cannot_review_own_change_or_as_member(self):
        c = self.submit("lead", BASE + " leader adds words")
        self.assertEqual(self.review("lead", c, "approve").status_code, 403)
        c2 = self.submit("mem", BASE + " member adds words")
        self.assertEqual(self.review("mem", c2, "approve").status_code, 403)
        self.assertEqual(self.review("inst", c2, "approve").status_code, 403)

    def test_peer_leader_can_review_a_leaders_change(self):
        self.login("lead")
        mem_m = ProjectMembership.objects.get(project=self.p, user=self.mem)
        self.client.post(reverse("projects:member_role", args=[self.p.pk, mem_m.pk]))
        c = self.submit("lead", BASE + " leader adds words")
        self.review("mem", c, "approve")
        c.refresh_from_db()
        self.assertEqual(c.status, "approved")

    def test_validation_no_change_and_missing_tag(self):
        self.login("mem")
        url = reverse("projects:change_create", args=[self.p.pk])
        r = self.client.post(url, {"proposed_text": BASE, "tag": "addition"})
        self.assertContains(r, "No changes detected")
        r = self.client.post(url, {"proposed_text": BASE + " more", "tag": ""})
        self.assertContains(r, "required")
        self.assertFalse(ChangeSubmission.objects.exists())

    def test_non_member_and_instructor_cannot_submit(self):
        for name in ("other", "inst", "adm"):
            self.login(name)
            r = self.client.post(reverse("projects:change_create", args=[self.p.pk]), {"proposed_text": BASE + " x", "tag": "addition"})
            self.assertEqual(r.status_code, 403, name)

    def test_stale_change_cannot_merge_and_edit_starts_from_latest(self):
        a = self.submit("mem", BASE + " alpha beta")
        b = self.submit("lead", BASE + " gamma delta")  # lead's change; mem reviews after promotion
        self.review("lead", a, "approve")
        self.login("lead")
        mem_m = ProjectMembership.objects.get(project=self.p, user=self.mem)
        self.client.post(reverse("projects:member_role", args=[self.p.pk, mem_m.pk]))
        r = self.review("mem", b, "approve")
        b.refresh_from_db()
        self.assertEqual(b.status, "pending")
        self.assertTrue(b.is_stale)
        self.login("lead")
        page = self.client.get(reverse("projects:change_edit", args=[b.pk]))
        self.assertContains(page, "latest official text")
        self.assertContains(page, "alpha beta")

    def test_author_edit_delete_only_while_pending(self):
        c = self.submit("mem", BASE + " one more")
        self.login("lead")
        self.assertEqual(self.client.get(reverse("projects:change_edit", args=[c.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("projects:change_delete", args=[c.pk])).status_code, 403)
        self.login("mem")
        self.client.post(reverse("projects:change_edit", args=[c.pk]), {"proposed_text": BASE + " one more two", "tag": "addition"})
        c.refresh_from_db()
        self.assertTrue(c.proposed_text.endswith("two"))
        self.review("lead", c, "approve")
        self.login("mem")
        self.assertEqual(self.client.post(reverse("projects:change_delete", args=[c.pk])).status_code, 403)

    def test_author_can_delete_pending(self):
        c = self.submit("mem", BASE + " temp words")
        self.login("mem")
        self.client.post(reverse("projects:change_delete", args=[c.pk]))
        self.assertFalse(ChangeSubmission.objects.filter(pk=c.pk).exists())

    def test_change_visibility(self):
        c = self.submit("mem", BASE + " visible words")
        self.login("other")
        self.assertEqual(self.client.get(reverse("projects:change_detail", args=[c.pk])).status_code, 403)
        self.login("inst")
        self.assertEqual(self.client.get(reverse("projects:change_detail", args=[c.pk])).status_code, 200)


class PerProjectPointsTests(Base):
    """Points and leaderboards are per project: top in project 1, low in project 2."""

    def test_points_do_not_mix_between_projects(self):
        self.login("lead")
        self.client.post(reverse("projects:create"), {"class_code": self.section.code, "name": "Paper Two", "description": "", "current_text": BASE})
        p2 = Project.objects.get(name="Paper Two")
        self.client.post(reverse("projects:member_add", args=[p2.pk]), {"username": "mem", "role": "member"})

        big = self.submit("mem", BASE + " " + " ".join(f"w{i}" for i in range(20)), "addition", self.p)   # 20 pts
        small = self.submit("mem", BASE + " tiny", "addition", p2)                                         # 1 pt
        self.review("lead", big, "approve")
        self.review("lead", small, "approve")

        top1 = self.p.leaderboard()
        top2 = p2.leaderboard()
        self.assertEqual((top1[0]["membership"].user.username, top1[0]["points"]), ("mem", Decimal("20.0")))
        pts2 = {r["membership"].user.username: r["points"] for r in top2}
        self.assertEqual(pts2["mem"], Decimal("1.0"))
        self.assertEqual(pts2["lead"], Decimal("0"))

        self.login("mem")
        dash = self.client.get(reverse("accounts:dashboard_student"))
        self.assertContains(dash, "20.0")
        self.assertContains(dash, "1.0")

    def test_leaderboard_ranks_ties_and_includes_zero(self):
        c = self.submit("mem", BASE + " a b c")
        self.review("lead", c, "approve")
        rows = self.p.leaderboard()
        self.assertEqual([r["rank"] for r in rows], [1, 2])
        self.assertEqual(rows[0]["membership"].user.username, "mem")
        self.assertEqual(rows[1]["points"], Decimal("0"))

    def test_rejected_and_pending_earn_nothing(self):
        c1 = self.submit("mem", BASE + " pending words")
        c2 = self.submit("mem", BASE + " rejected words too")
        self.review("lead", c2, "reject", note="no")
        self.assertEqual(self.p.leaderboard()[0]["points"], Decimal("0"))


class BonusTests(Base):
    """Charter objective 4: the reviewer can apply a capped bonus; it shows in the member's total instantly."""

    def pending_addition(self, words=4, who="mem"):
        """A fresh pending change that adds `words` new words to the CURRENT official text."""
        self.p.refresh_from_db()
        tag = ChangeSubmission.objects.count()
        extra = " ".join(f"n{tag}x{i}" for i in range(words))
        return self.submit(who, f"{self.p.current_text} {extra}", "addition")

    def approve_with_bonus(self, change, bonus, note="Strong citation"):
        self.login("lead")
        return self.client.post(
            reverse("projects:change_review", args=[change.pk]),
            {"decision": "approve", "review_note": note, "bonus": bonus},
            follow=True,
        )

    def test_cap_is_ten_points(self):
        self.assertEqual(MAX_BONUS, Decimal("10"))

    def test_valid_bonus_amounts_are_added_to_word_points(self):
        for raw in ("", "0", "0.5", "1", "5.5", "9.9", "10"):  # 7 sample cases, including the cap itself
            with self.subTest(bonus=raw):
                change = self.pending_addition(words=4)  # 4 word points
                self.approve_with_bonus(change, raw)
                change.refresh_from_db()
                expected_bonus = Decimal(raw or "0")
                self.assertEqual(change.status, "approved")
                self.assertEqual(change.bonus_points, expected_bonus)
                self.assertEqual(change.word_points, Decimal("4"))
                self.assertEqual(change.points, Decimal("4") + expected_bonus)

    def test_invalid_bonus_is_refused_and_nothing_is_merged(self):
        for raw in ("10.1", "11", "100", "-1", "-0.5", "abc", "1.25", "NaN", "Infinity"):  # 9 sample cases
            with self.subTest(bonus=raw):
                change = self.pending_addition()
                before = Project.objects.get(pk=self.p.pk).current_text
                response = self.approve_with_bonus(change, raw)
                change.refresh_from_db()
                self.p.refresh_from_db()
                self.assertEqual(change.status, "pending")
                self.assertEqual((change.points, change.bonus_points), (Decimal("0"), Decimal("0")))
                self.assertEqual(self.p.current_text, before)
                self.assertContains(response, "bonus")
                change.delete()  # keep the official text and queue clean for the next case

    def test_bonus_needs_a_review_note(self):
        change = self.pending_addition()
        response = self.approve_with_bonus(change, "3", note="")
        change.refresh_from_db()
        self.assertEqual(change.status, "pending")
        self.assertContains(response, "explain the bonus")
        self.approve_with_bonus(change, "3", note="Fixed the key argument")
        change.refresh_from_db()
        self.assertEqual((change.status, change.points), ("approved", Decimal("7")))

    def test_bonus_is_ignored_when_rejecting(self):
        change = self.pending_addition()
        self.login("lead")
        self.client.post(
            reverse("projects:change_review", args=[change.pk]),
            {"decision": "reject", "review_note": "Off topic", "bonus": "5"},
        )
        change.refresh_from_db()
        self.assertEqual((change.status, change.points, change.bonus_points), ("rejected", Decimal("0"), Decimal("0")))

    def test_bonus_works_on_revisions(self):
        change = self.submit("mem", BASE.replace("quick", "speedy").replace("lazy", "sleepy"), "revision")  # 1.0 pt
        self.approve_with_bonus(change, "2")
        change.refresh_from_db()
        self.assertEqual((change.word_points, change.bonus_points, change.points), (Decimal("1.0"), Decimal("2"), Decimal("3.0")))

    def test_bonus_updates_the_leaderboard_instantly(self):
        self.approve_with_bonus(self.pending_addition(words=4), "7")
        rows = {r["membership"].user.username: r["points"] for r in self.p.leaderboard()}
        self.assertEqual(rows["mem"], Decimal("11.0"))
        self.assertEqual(rows["lead"], Decimal("0"))

    def test_bonus_is_per_change_not_per_project(self):
        for _ in range(2):
            self.approve_with_bonus(self.pending_addition(words=1), "10")
        rows = {r["membership"].user.username: r["points"] for r in self.p.leaderboard()}
        self.assertEqual(rows["mem"], Decimal("22.0"))  # (1 + 10) x 2

    def test_bonus_breakdown_shown_on_change_page(self):
        change = self.pending_addition()
        self.approve_with_bonus(change, "2.5")
        page = self.client.get(reverse("projects:change_detail", args=[change.pk]))
        self.assertContains(page, "Reviewer bonus")
        self.assertContains(page, "+2.5")

    def test_bonus_input_only_for_a_reviewing_leader(self):
        change = self.pending_addition()
        self.login("lead")
        self.assertContains(self.client.get(reverse("projects:change_detail", args=[change.pk])), 'name="bonus"')
        self.login("mem")  # the author cannot review their own change
        self.assertNotContains(self.client.get(reverse("projects:change_detail", args=[change.pk])), 'name="bonus"')
        self.login("inst")  # instructors are read-only
        self.assertNotContains(self.client.get(reverse("projects:change_detail", args=[change.pk])), 'name="bonus"')

    def test_non_leaders_and_authors_cannot_award_a_bonus(self):
        change = self.pending_addition(who="mem")
        for who in ("mem", "other", "inst"):
            self.login(who)
            response = self.client.post(
                reverse("projects:change_review", args=[change.pk]),
                {"decision": "approve", "review_note": "me", "bonus": "10"},
            )
            self.assertEqual(response.status_code, 403, who)
        change.refresh_from_db()
        self.assertEqual((change.status, change.bonus_points), ("pending", Decimal("0")))

    def test_merge_is_exactly_the_proposed_text_with_a_bonus(self):
        change = self.pending_addition()
        self.approve_with_bonus(change, "4")
        self.p.refresh_from_db()
        self.assertEqual(self.p.current_text, change.proposed_text)


class TextLengthCapTests(Base):
    """The diff must stay fast (charter: under 10 seconds), so texts are capped at MAX_WORDS words."""

    def words(self, n):
        return " ".join(f"w{i}" for i in range(n))

    def test_limit_is_5000_words(self):
        self.assertEqual(MAX_WORDS, 5000)

    def test_new_project_baseline_at_the_limit_is_accepted(self):
        self.login("lead")
        self.client.post(reverse("projects:create"), {"class_code": self.section.code, "name": "Big Paper", "description": "", "current_text": self.words(MAX_WORDS)})
        self.assertTrue(Project.objects.filter(name="Big Paper").exists())

    def test_new_project_baseline_over_the_limit_is_refused(self):
        self.login("lead")
        response = self.client.post(
            reverse("projects:create"), {"class_code": self.section.code, "name": "Huge Paper", "description": "", "current_text": self.words(MAX_WORDS + 1)}
        )
        self.assertContains(response, "too long")
        self.assertContains(response, "5,001 words")
        self.assertFalse(Project.objects.filter(name="Huge Paper").exists())

    def test_change_at_the_limit_is_accepted(self):
        self.login("lead")
        self.client.post(reverse("projects:create"), {"class_code": self.section.code, "name": "Big Paper", "description": "", "current_text": self.words(MAX_WORDS - 1)})
        big = Project.objects.get(name="Big Paper")
        self.login("lead")
        self.client.post(reverse("projects:change_create", args=[big.pk]), {"proposed_text": self.words(MAX_WORDS - 1) + " last", "tag": "addition"})
        self.assertEqual(ChangeSubmission.objects.filter(project=big).count(), 1)

    def test_change_over_the_limit_is_refused(self):
        self.login("lead")
        self.client.post(reverse("projects:create"), {"class_code": self.section.code, "name": "Big Paper", "description": "", "current_text": self.words(MAX_WORDS)})
        big = Project.objects.get(name="Big Paper")
        self.login("lead")
        response = self.client.post(
            reverse("projects:change_create", args=[big.pk]), {"proposed_text": self.words(MAX_WORDS) + " one more", "tag": "addition"}
        )
        self.assertContains(response, "too long")
        self.assertEqual(ChangeSubmission.objects.filter(project=big).count(), 0)

    def test_editing_a_change_over_the_limit_is_refused(self):
        change = self.submit("mem", BASE + " fine edit")
        self.login("mem")
        response = self.client.post(
            reverse("projects:change_edit", args=[change.pk]), {"proposed_text": self.words(MAX_WORDS + 5), "tag": "addition"}
        )
        self.assertContains(response, "too long")
        change.refresh_from_db()
        self.assertTrue(change.proposed_text.endswith("fine edit"))


class ClassCodeTests(Base):
    """Class codes: students enter a code when creating a project; an instructor sees only their own classes."""

    def create_project(self, who, name, code):
        self.login(who)
        return self.client.post(
            reverse("projects:create"), {"class_code": code, "name": name, "description": "", "current_text": BASE}
        )

    # ---- codes and classes
    def test_generated_codes_are_six_unambiguous_characters_and_unique(self):
        from .models import CODE_ALPHABET, generate_class_code

        codes = set()
        for _ in range(100):
            code = generate_class_code()
            self.assertEqual(len(code), 6)
            self.assertTrue(set(code) <= set(CODE_ALPHABET))
            self.assertNotIn(code, codes)
            ClassSection.objects.create(name=f"c{len(codes)}", instructor=self.inst, code=code)
            codes.add(code)
        self.assertFalse(set("0O1I") & set(CODE_ALPHABET))

    def test_instructor_creates_a_class_and_sees_its_code(self):
        self.login("inst")
        response = self.client.post(reverse("projects:class_list"), {"name": "IT317 - G2"}, follow=True)
        section = ClassSection.objects.get(name="IT317 - G2")
        self.assertEqual(section.instructor, self.inst)
        self.assertContains(response, section.code)

    def test_class_names_are_unique_per_instructor_only(self):
        self.login("inst")
        r = self.client.post(reverse("projects:class_list"), {"name": "it317 g1"}, follow=True)
        self.assertContains(r, "already have a class")
        other = mkuser("inst2", "instructor")
        self.client.logout()
        self.client.login(username="inst2", password=PW)
        self.client.post(reverse("projects:class_list"), {"name": "IT317 G1"})
        self.assertEqual(ClassSection.objects.filter(name="IT317 G1").count(), 2)

    def test_only_instructors_and_admins_open_the_class_page(self):
        for who, expected in (("lead", 403), ("inst", 200), ("adm", 200)):
            self.login(who)
            self.assertEqual(self.client.get(reverse("projects:class_list")).status_code, expected, who)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("projects:class_list")).status_code, 302)

    def test_class_page_lists_only_my_classes_with_project_counts(self):
        mkuser("inst2", "instructor")
        ClassSection.objects.create(name="Other Class", instructor=User.objects.get(username="inst2"))
        self.login("inst")
        page = self.client.get(reverse("projects:class_list"))
        self.assertContains(page, "IT317 G1")
        self.assertNotContains(page, "Other Class")
        self.assertEqual(page.context["sections"][0].project_count, 1)

    # ---- creating a project with a code
    def test_project_is_linked_to_the_class_of_the_code(self):
        self.assertEqual(self.p.section, self.section)

    def test_code_is_required_and_must_match_a_class(self):
        self.login("lead")
        r = self.client.post(reverse("projects:create"), {"name": "No Code", "description": "", "current_text": BASE})
        self.assertContains(r, "required")
        r = self.create_project("lead", "Bad Code", "ZZZZZZ")
        self.assertContains(r, "No class matches that code")
        self.assertFalse(Project.objects.filter(name__in=["No Code", "Bad Code"]).exists())

    def test_code_ignores_case_spaces_and_dashes(self):
        code = self.section.code
        for i, typed in enumerate((code.lower(), f" {code[:3]}-{code[3:]} ", f"{code[:2]} {code[2:4]} {code[4:]}")):
            self.create_project("lead", f"Typed {i}", typed)
            self.assertEqual(Project.objects.get(name=f"Typed {i}").section, self.section)

    def test_project_page_shows_the_class_and_a_project_keeps_its_class_when_edited(self):
        other = ClassSection.objects.create(name="Other Class", instructor=self.inst)
        self.login("lead")
        self.assertContains(self.client.get(reverse("projects:detail", args=[self.p.pk])), "Class: IT317 G1")
        form_page = self.client.get(reverse("projects:edit", args=[self.p.pk]))
        self.assertNotContains(form_page, "class_code")
        self.client.post(reverse("projects:edit", args=[self.p.pk]), {"name": "Renamed", "description": "", "class_code": other.code})
        self.p.refresh_from_db()
        self.assertEqual((self.p.name, self.p.section), ("Renamed", self.section))

    # ---- instructors only see their own classes
    def other_instructor_setup(self):
        inst2 = mkuser("inst2", "instructor")
        section2 = ClassSection.objects.create(name="Other Class", instructor=inst2)
        p2 = Project.objects.create(name="Other Paper", current_text=BASE, created_by=self.other, section=section2)
        ProjectMembership.objects.create(project=p2, user=self.other, role="leader")
        return inst2, p2

    def test_instructor_cannot_open_another_instructors_project(self):
        inst2, p2 = self.other_instructor_setup()
        change = self.submit("mem", BASE + " visible words")
        self.login("inst2")
        self.assertEqual(self.client.get(reverse("projects:detail", args=[self.p.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("projects:change_detail", args=[change.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("projects:detail", args=[p2.pk])).status_code, 200)
        self.login("inst")  # and the first instructor still sees their own
        self.assertEqual(self.client.get(reverse("projects:detail", args=[self.p.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("projects:detail", args=[p2.pk])).status_code, 403)

    def test_project_list_and_dashboard_only_show_my_classes(self):
        inst2, p2 = self.other_instructor_setup()
        self.submit("mem", BASE + " pending words")  # one pending change in class 1
        self.login("inst")
        listing = self.client.get(reverse("projects:list"))
        self.assertContains(listing, "Paper One")
        self.assertNotContains(listing, "Other Paper")
        dash = self.client.get(reverse("accounts:dashboard_instructor"))
        self.assertEqual([p.name for p in dash.context["projects"]], ["Paper One"])
        self.assertEqual((dash.context["pending_total"], dash.context["approved_total"]), (1, 0))
        self.login("inst2")
        dash2 = self.client.get(reverse("accounts:dashboard_instructor"))
        self.assertEqual([p.name for p in dash2.context["projects"]], ["Other Paper"])
        self.assertEqual((dash2.context["pending_total"], dash2.context["approved_total"]), (0, 0))

    def test_admin_still_sees_every_project(self):
        self.other_instructor_setup()
        self.login("adm")
        listing = self.client.get(reverse("projects:list"))
        self.assertContains(listing, "Paper One")
        self.assertContains(listing, "Other Paper")

    def test_projects_without_a_class_are_hidden_from_instructors(self):
        legacy = Project.objects.create(name="Legacy Paper", current_text=BASE, created_by=self.other)
        ProjectMembership.objects.create(project=legacy, user=self.other, role="leader")
        self.login("inst")
        self.assertEqual(self.client.get(reverse("projects:detail", args=[legacy.pk])).status_code, 403)
        self.assertNotContains(self.client.get(reverse("projects:list")), "Legacy Paper")
        self.login("other")  # its members and admins can still use it
        self.assertEqual(self.client.get(reverse("projects:detail", args=[legacy.pk])).status_code, 200)
        self.login("adm")
        self.assertContains(self.client.get(reverse("projects:list")), "Legacy Paper")

    def test_instructors_stay_read_only_in_their_own_classes(self):
        change = self.submit("mem", BASE + " words here")
        self.assertEqual(self.review("inst", change, "approve").status_code, 403)
        self.login("inst")
        r = self.client.post(reverse("projects:change_create", args=[self.p.pk]), {"proposed_text": BASE + " x", "tag": "addition"})
        self.assertEqual(r.status_code, 403)

    def test_admin_site_manages_classes_and_assigns_legacy_projects(self):
        self.login("adm")
        self.assertContains(self.client.get(reverse("admin:projects_classsection_changelist")), self.section.code)
        legacy = Project.objects.create(name="Legacy Paper", current_text=BASE, created_by=self.other)
        self.assertContains(self.client.get(reverse("admin:projects_project_change", args=[legacy.pk])), "section")


class DashboardTests(Base):
    def test_dashboards_render_for_each_role(self):
        c = self.submit("mem", BASE + " dash words")
        for name, text in (("lead", "Changes to review"), ("mem", "My pending"), ("inst", "Projects in your classes"), ("adm", "Projects")):
            self.login(name)
            r = self.client.get(reverse("accounts:dashboard"), follow=True)
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, text)
        self.login("mem")
        self.assertContains(self.client.get(reverse("projects:my_changes")), "Paper One")
        self.login("inst")
        self.assertEqual(self.client.get(reverse("projects:my_changes")).status_code, 403)


# ------------------------------------------------------------ PD3 hardening tests
def _boom(request):
    raise RuntimeError("boom")


urlpatterns = [path("boom/", _boom)]  # used only by the 500-page test below


class ErrorPageTests(Base):
    def test_unknown_project_id_shows_custom_404(self):
        response = self.client.get(reverse("projects:detail", args=[999999]))
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "Page not found", status_code=404)

    def test_unknown_change_id_shows_custom_404(self):
        response = self.client.get(reverse("projects:change_detail", args=[999999]))
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "Page not found", status_code=404)

    def test_unknown_url_shows_custom_404(self):
        response = self.client.get("/this/page/does/not/exist/")
        self.assertContains(response, "Page not found", status_code=404)

    @override_settings(ROOT_URLCONF="projects.tests")
    def test_server_error_shows_custom_500(self):
        self.client.raise_request_exception = False
        response = self.client.get("/boom/")
        self.assertContains(response, "Something went wrong", status_code=500)
        self.assertNotContains(response, "RuntimeError", status_code=500)


class HardeningTests(Base):
    def test_instructor_dashboard_shows_project_data(self):
        self.login("inst")
        response = self.client.get(self.inst.dashboard_url)
        self.assertContains(response, "Paper One")
        self.assertEqual(response.context["projects"].count(), 1)

    def test_delete_actions_reject_get_requests(self):
        change = self.submit("mem", BASE + " and a new ending")
        response = self.client.get(reverse("projects:change_delete", args=[change.pk]))
        self.assertEqual(response.status_code, 405)
        self.assertTrue(ChangeSubmission.objects.filter(pk=change.pk).exists())
        self.login("lead")
        self.client.get(reverse("projects:delete", args=[self.p.pk]))  # only shows the confirmation page
        self.assertTrue(Project.objects.filter(pk=self.p.pk).exists())

    def test_submitting_a_change_redirects_to_prevent_double_post(self):
        self.login("mem")
        response = self.client.post(
            reverse("projects:change_create", args=[self.p.pk]), {"proposed_text": BASE + " extra words here", "tag": "addition"}
        )
        self.assertEqual(response.status_code, 302)

    def test_removing_a_member_rolls_back_if_a_step_fails(self):
        change = self.submit("mem", BASE + " and a new ending")
        membership = ProjectMembership.objects.get(project=self.p, user=self.mem)
        self.login("lead")
        self.client.raise_request_exception = False
        with mock.patch.object(ProjectMembership, "delete", side_effect=RuntimeError("fail")):
            response = self.client.post(reverse("projects:member_remove", args=[self.p.pk, membership.pk]))
        self.assertEqual(response.status_code, 500)
        self.assertTrue(ChangeSubmission.objects.filter(pk=change.pk).exists())  # pending change was not lost
        self.assertTrue(ProjectMembership.objects.filter(pk=membership.pk).exists())

    def test_user_with_submissions_cannot_be_deleted(self):
        self.submit("mem", BASE + " and a new ending")
        with self.assertRaises(ProtectedError):
            self.mem.delete()
