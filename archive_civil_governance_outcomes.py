"""Project scoped governance outcomes as sourced T03 institutional relationship records."""
from archive_public_source_additions import official_disposition_rows

SCHEMA = "zgclab.civil-governance-outcomes.v1"
CA = "https://oag.ca.gov/system/files/attachments/press-docs/"
ROUTES = {
    "signed_conditional_non_objection": {
        "identity": (5775050, "CA-AG-OPENAI-2025-10-27", "2025-10-27", "OpenAI, Inc.",
                     "California Department of Justice", "nonprofit party to regulator agreement"),
        "pages": {"parties": 1, "control": 2, "notice": 4, "condition": 5, "effect": 6},
        "anchors": {"parties": "Attorney General of California", "control": "So long as the NFP holds Class N Common Stock",
                    "notice": "at least 21 days", "condition": "shall not object to the Recapitalization",
                    "effect": "becomes effective upon the signing of all Parties"},
    },

}


def civil_governance_outcomes(packets, approved, existing, public_url, display_value):
    for packet in packets:
        case, evidence = packet["case"], packet["evidence"]
        route = ROUTES.get(case.get("disposition"))
        identity = tuple(case.get(k) for k in ("ktid", "case_id", "decision_on", "subject_legal_name",
                                              "counterparty_legal_name", "institution_role"))
        if (not route or identity != route["identity"] or set(evidence) != set(route["pages"]) or
                any(ref["physical_page"] != route["pages"][name] or route["anchors"][name] not in ref["quote"]
                    for name, ref in evidence.items()) or
                {row["tab"] for row in packet["candidate_rows"]} != {"T03"}):
            raise ValueError("Governance record must retain the exact institution, legal role and documented scope")
        if (len({(ref["source_url"], ref["source_sha256"]) for ref in evidence.values()}) != 1 or
                any(not ref["source_url"].startswith(CA + "Final%20Executed%20MOU%20Between%20OpenAI%20and%20California%20AG")
                    for ref in evidence.values())):
            raise ValueError("Recapitalization conditions need their signed California memorandum")
    return official_disposition_rows(
        packets, "T03", approved, existing, public_url, display_value, schema=SCHEMA,
        paths={"oag.ca.gov": "/system/files/attachments/press-docs/"},
    )
