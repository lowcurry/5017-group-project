import unittest

from report_delivery import peak_delivery


class PeakDeliveryTest(unittest.TestCase):
    def test_published_wrong_quote_counts_as_error_and_stays_automatic(self):
        peak = {"rule": "peak_follow_up_hour", "path": "recovery",
                "action": "2023-06-15T09:00:00Z", "outcome": "correct"}
        counts = peak_delivery([peak], {"released": True, "raw_state": "incorrect"})
        self.assertEqual(counts["automatic_errors"], 1)
        self.assertEqual(counts["correct_peak_and_quote"], 0)
        self.assertEqual(counts["additional_referrals"], 0)

    def test_withheld_quote_adds_a_referral_only_when_the_peak_is_available(self):
        peak = {"rule": "peak_follow_up_hour", "path": "recovery",
                "action": "2023-06-15T09:00:00Z", "outcome": "correct"}
        quote = {"released": False, "raw_state": "correct"}
        self.assertEqual(peak_delivery([peak], quote)["additional_referrals"], 1)
        unavailable = {**peak, "action": None, "outcome": "deferred"}
        self.assertEqual(peak_delivery([unavailable], quote)["additional_referrals"], 0)


if __name__ == "__main__":
    unittest.main()
