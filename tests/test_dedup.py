import unittest
from datetime import datetime, timedelta

from jobhunter.offers import (
    deduplicate_offers_by_recipient,
    deduplicate_offers_by_title_company,
    email_matches_name,
    is_personal_email,
    is_unknown_company,
    looks_like_job_seeker_contact,
    normalize_email,
    was_already_applied,
    was_recipient_contacted,
)


def _days_ago(days):
    return (datetime.now() - timedelta(days=days)).isoformat()


class DeduplicationTests(unittest.TestCase):
    def test_keeps_same_title_for_different_companies(self):
        offers = [
            {"job_title": "Backend Developer", "company": "Acme"},
            {"job_title": "Backend Developer", "company": "Globex"},
        ]

        result = deduplicate_offers_by_title_company(offers)

        self.assertEqual(len(result), 2)

    def test_deduplicates_same_title_same_company(self):
        offers = [
            {"job_title": "Backend Developer", "company": "Acme"},
            {"job_title": "Backend Developer", "company": "Acme"},
        ]

        result = deduplicate_offers_by_title_company(offers)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["company"], "Acme")

    def test_deduplicates_with_normalized_values(self):
        offers = [
            {"job_title": "Backend Developer!!", "company": "ACME Inc."},
            {"job_title": " backend developer ", "company": "acme-inc"},
        ]

        result = deduplicate_offers_by_title_company(offers)

        self.assertEqual(len(result), 1)


class RecipientDeduplicationTests(unittest.TestCase):
    def test_same_email_with_different_titles_keeps_first(self):
        offers = [
            {"job_title": "Desarrollador Backend", "company": "Empresa", "contact_email": "hr@acme.com"},
            {"job_title": "Backend / Full Stack", "company": "No especificada", "contact_email": "HR@acme.com "},
        ]

        result = deduplicate_offers_by_recipient(offers)

        self.assertEqual(result, [offers[0]])

    def test_offers_without_email_are_not_merged(self):
        offers = [{"contact_email": None}, {"contact_email": ""}]

        self.assertEqual(len(deduplicate_offers_by_recipient(offers)), 2)


class NormalizeEmailTests(unittest.TestCase):
    def test_lowercases_and_strips(self):
        self.assertEqual(normalize_email("  HR@Acme.COM "), "hr@acme.com")

    def test_null_markers_become_empty(self):
        for value in (None, "", "null", "None", "N/A", "no encontrado"):
            self.assertEqual(normalize_email(value), "")


class CooldownTests(unittest.TestCase):
    def test_recipient_contacted_within_cooldown(self):
        apps = [{"date": _days_ago(45), "sent_to": "hr@acme.com"}]

        self.assertTrue(was_recipient_contacted(apps, "HR@acme.com"))

    def test_recipient_contacted_outside_cooldown(self):
        apps = [{"date": _days_ago(61), "sent_to": "hr@acme.com"}]

        self.assertFalse(was_recipient_contacted(apps, "hr@acme.com"))

    def test_test_send_does_not_block_recruiter(self):
        apps = [{"date": _days_ago(1), "sent_to": "me@gmail.com", "recruiter_email": "hr@acme.com"}]

        self.assertFalse(was_recipient_contacted(apps, "hr@acme.com"))

    def test_unreadable_date_counts_as_recent(self):
        apps = [{"date": "ayer", "sent_to": "hr@acme.com"}]

        self.assertTrue(was_recipient_contacted(apps, "hr@acme.com"))

    def test_empty_email_is_never_contacted(self):
        apps = [{"date": _days_ago(1), "sent_to": ""}]

        self.assertFalse(was_recipient_contacted(apps, None))

    def test_already_applied_keeps_30_day_window(self):
        recent = [{"date": _days_ago(10), "company": "Acme", "job_title": "Dev"}]
        old = [{"date": _days_ago(31), "company": "Acme", "job_title": "Dev"}]

        self.assertTrue(was_already_applied(recent, "ACME", "dev"))
        self.assertFalse(was_already_applied(old, "Acme", "Dev"))


class JobSeekerContactTests(unittest.TestCase):
    def test_personal_email(self):
        self.assertTrue(is_personal_email("someone@Gmail.com"))
        self.assertFalse(is_personal_email("hr@acme.com"))

    def test_unknown_company(self):
        for value in ("Empresa", "No especificada", "No especificada (Publicado por intermediario)", "", None,
                      "Airline/Aviation domain (company name not specified)", "Desconocida"):
            self.assertTrue(is_unknown_company(value), value)
        for value in ("Acme", "Confidencial", "Parth Global Consultants"):
            self.assertFalse(is_unknown_company(value), value)

    def test_email_matches_name_with_accents(self):
        self.assertTrue(email_matches_name("santitomayala07@gmail.com", "Santiago Tomás Ayala"))
        self.assertTrue(email_matches_name("eli.kun.95@gmail.com", "Eli Taboada Rojas"))
        self.assertFalse(email_matches_name("talent@gmail.com", "Ana Li"))
        self.assertFalse(email_matches_name("x@gmail.com", None))

    def test_candidate_with_gmail_and_unknown_company(self):
        offer = {"contact_email": "eli.kun.95@gmail.com", "company": "Empresa",
                 "author_name": "Eli Taboada Rojas"}

        self.assertTrue(looks_like_job_seeker_contact(offer))

    def test_recruiter_page_with_gmail_and_known_company(self):
        offer = {"contact_email": "recruitment.voltara@gmail.com", "company": "Voltara",
                 "author_name": "Voltara Recruitment"}

        self.assertFalse(looks_like_job_seeker_contact(offer))

    def test_corporate_domain_is_never_a_candidate(self):
        offer = {"contact_email": "maria@acme.com", "company": "Empresa", "author_name": "Maria Lopez"}

        self.assertFalse(looks_like_job_seeker_contact(offer))

    def test_gmail_unrelated_to_author_is_kept(self):
        offer = {"contact_email": "talentpartners@gmail.com", "company": "No especificada",
                 "author_name": "Ana Ruiz"}

        self.assertFalse(looks_like_job_seeker_contact(offer))


if __name__ == "__main__":
    unittest.main()
