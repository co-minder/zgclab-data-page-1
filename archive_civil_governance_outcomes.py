"""Project scoped governance outcomes as sourced T03 institutional relationship records."""
from archive_public_source_additions import official_disposition_rows

SCHEMA = "zgclab.civil-governance-outcomes.v1"
CA = "https://oag.ca.gov/system/files/attachments/press-docs/"
COURT = "https://clearinghouse-umich-production.s3.amazonaws.com/media/doc/"
ROUTES = {
    "signed_conditional_non_objection": {
        "identity": (5775050, "CA-AG-OPENAI-2025-10-27", "2025-10-27", "OpenAI, Inc.",
                     "California Department of Justice", "nonprofit party to regulator agreement"),
        "pages": {"parties": 1, "control": 2, "notice": 4, "condition": 5, "effect": 6},
        "anchors": {"parties": "Attorney General of California", "control": "So long as the NFP holds Class N Common Stock",
                    "notice": "at least 21 days", "condition": "shall not object to the Recapitalization",
                    "effect": "becomes effective upon the signing of all Parties"},
    },
    "preliminary_injunction_for_fy2025_disbursements": {
        "identity": (1001350, "1:25-cv-00648-DLF", "2025-08-11", "National Endowment for Democracy",
                     "United States of America et al.", "grantee plaintiff and beneficiary of preliminary relief"),
        "pages": {"parties": 1, "order": 1, "financial_effect": 12, "finding_actor": 7},
        "anchors": {"parties": "NATIONAL ENDOWMENT FOR DEMOCRACY, Plaintiff",
                    "order": "Motion for a Preliminary Injunction",
                    "financial_effect": "withholding the $95 million in appropriated funds",
                    "finding_actor": "the defendants are withholding funding"},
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
        if case["ktid"] == 5775050:
            if (len({(ref["source_url"], ref["source_sha256"]) for ref in evidence.values()}) != 1 or
                    any(not ref["source_url"].startswith(CA + "Final%20Executed%20MOU%20Between%20OpenAI%20and%20California%20AG")
                        for ref in evidence.values())):
                raise ValueError("Recapitalization conditions need their signed California memorandum")
        else:
            order, opinion = COURT + "162564.pdf", COURT + "162563.pdf"
            if ({evidence[k]["source_url"] for k in ("parties", "order")} != {order} or
                    {evidence[k]["source_url"] for k in ("financial_effect", "finding_actor")} != {opinion} or
                    "GRANTED" not in evidence["order"]["quote"] or "fiscal year 2025" not in evidence["order"]["quote"]):
                raise ValueError("Grant relationship requires the matching federal preliminary order and opinion")
    return official_disposition_rows(
        packets, "T03", approved, existing, public_url, display_value, schema=SCHEMA,
        paths={"oag.ca.gov": "/system/files/attachments/press-docs/",
               "clearinghouse-umich-production.s3.amazonaws.com": "/media/doc/"},
    )
