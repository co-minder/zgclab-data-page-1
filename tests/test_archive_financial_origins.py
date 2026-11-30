import json
from unittest import TestCase
from unittest.mock import patch

from archive_customer_tables import extension_tables


class FinancialOriginsTests(TestCase):
    institution = 10
    filing = "https://agency.example/annual-filing"
    announcement = "https://organization.example/annual-announcement"
    article = "https://publisher.example/annual-results"
    post = "https://platform.example/official-post"

    def build(self, *, candidates, observations=(), official=()):
        ledgers = {
            "raw-observations/financial_filing_facts.jsonl":
                "\n".join(json.dumps(obs) for obs in observations),
            "source-tables/reviewed_news.csv":
                f"ktid,source_id,url\n{self.institution},news-1,{self.article}\n",
            "source-tables/reviewed_social.csv":
                f"ktid,source_id,url\n{self.institution},social-1,{self.post}\n",
            "source-tables/project_and_publication.csv":
                "ktid,kind,evidence_policy,title,url,published_at\n",
        }

        def read_signed(root, sums, path):
            return ledgers.get(path, "").encode()

        def public_url(url):
            return url if url.startswith("https://") else None

        bundle = {"original_financial": {"rows": candidates}}
        with patch("archive_source_catalogs.audited_metrics", return_value=iter(official)):
            return extension_tables(None, {}, {self.institution}, read_signed, public_url, bundle)["T17"]

    def candidate(self, dataset="reviewed_news", **fields):
        source_id, url = ("news-1", self.article) if dataset == "reviewed_news" else ("social-1", self.post)
        return {
            "kt_id": self.institution, "tab": "T17",
            "values": {"metric": "总资产", "period_end": "2025-12-31", "period_kind": "instant",
                       "value": 1000, "unit": "USD", "source_url": self.filing,
                       "filing_type": "issuer earnings report", **fields},
            "original_sources": [{"dataset": dataset, "source_id": source_id, "url": url}],
            "field_evidence": {"value": {"pointer": "table 1"}},
        }

    def official(self, key="filing-1", **fields):
        return (self.institution, self.filing, (key,), {
            "metric": "总资产", "period_end": "2025-12-31", "period_kind": "instant",
            "value": 1000, "unit": "USD", "filing_type": "10-K",
            "financial_statement_scope": "consolidated", "source_channel": "SEC 年度财务数据",
            "field_source_urls": {"value": self.filing}, **fields,
        })

    def test_raw_same_document_merges_both_signed_channels(self):
        observation = {"ktid": self.institution, "values": {
            "accession_number": "filing-1", "concept_name": "Assets", "fiscal_period_end": "2025-12-31",
            "evidence_url": self.filing, "period_kind": "instant", "fact_value": 1000,
            "unit": "USD", "form_type": "10-K",
        }}
        rows = self.build(observations=[observation], candidates=[
            self.candidate(), self.candidate("reviewed_social"), self.candidate(),
        ])
        self.assertEqual(rows, [{
            "kt_id": self.institution, "source_url": self.filing, "metric": "总资产",
            "period_end": "2025-12-31", "value": 1000, "unit": "USD", "filing_type": "10-K",
            "source_channel": "舆情表、社媒表", "source_urls": [self.filing, self.article, self.post],
        }])

    def test_same_scope_preserves_primary_document_and_field_evidence(self):
        rows = self.build(official=[self.official()], candidates=[
            self.candidate(source_url=self.announcement, financial_statement_scope="consolidated"),
        ])
        self.assertEqual(len(rows), 1)
        fact = rows[0]
        self.assertEqual(fact["source_channel"], "SEC 年度财务数据、舆情表")
        self.assertEqual(fact["source_url"], self.filing)
        self.assertEqual(fact["field_source_urls"], {"value": self.filing})
        self.assertEqual(fact["source_urls"], [self.filing, self.announcement, self.article])

    def test_different_scope_period_value_or_unit_stays_separate(self):
        for fields in (
            {"financial_statement_scope": "subsidiary"},
            {"financial_statement_scope": "consolidated", "period_kind": "duration"},
            {"financial_statement_scope": "consolidated", "unit": "CAD"},
            {"financial_statement_scope": "consolidated", "value": 999},
            {"financial_statement_scope": "consolidated", "period_end": "2026-12-31"},
            {},
        ):
            with self.subTest(fields=fields):
                rows = self.build(official=[self.official()], candidates=[self.candidate(**fields)])
                self.assertEqual(len(rows), 2)
                self.assertEqual({row["source_channel"] for row in rows}, {"SEC 年度财务数据", "舆情表"})

    def test_period_start_is_required_to_match_duration_facts(self):
        source = self.official(period_kind="duration", sec_period_start="2025-01-01")
        for start in ("2025-01-01", "2025-07-01", None):
            with self.subTest(start=start):
                candidate = self.candidate(period_kind="duration", period_start=start,
                                           financial_statement_scope="consolidated")
                rows = self.build(official=[source], candidates=[candidate])
                self.assertEqual(len(rows), 1 if start == "2025-01-01" else 2)

    def test_multiple_matches_do_not_assign_ambiguous_lineage(self):
        rows = self.build(official=[self.official(), self.official(key="filing-2")], candidates=[
            self.candidate(financial_statement_scope="consolidated"),
        ])
        self.assertEqual(len(rows), 3)
        self.assertFalse(any("source_urls" in row for row in rows))
