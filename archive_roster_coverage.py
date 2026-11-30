"""Count final archive coverage separately for each institution in the approved roster."""
import json
import re

from archive_bilingual import candidate_fields


def delivery_coverage(files, approved, logos):
    institutions = {
        kid: {"tabs": 0, "records": 0, "translation_needed": 0, "translation_shown": 0,
              "tagged_rows": 0, "logo": str(kid) in logos, "staff_rows": 0, "portraits": 0,
              "staff_sources": 0, "record_images": 0, "china_records": 0, "china_pending": 0,
              "china_model_rows": 0}
        for kid in sorted(approved)
    }
    tabs_by_institution = {kid: set() for kid in approved}
    for filename, content in files.items():
        tab = re.fullmatch(r"(T\d{2})_.+\.js", filename)
        if tab is None:
            continue
        code = tab[1]
        rows = json.loads(content.removeprefix(f"window.ZGCLAB_INST_{code} = ").strip().removesuffix(";"))
        for row in rows:
            kid = row["kt_id"]
            if kid not in institutions:
                raise ValueError("Archive coverage encountered a record outside the approved roster")
            stats = institutions[kid]
            tabs_by_institution[kid].add(code)
            stats["records"] += 1
            business = {key: value for key, value in row.items() if not key.startswith("archive_")}
            translations = row.get("archive_zh", {})
            for field, _ in candidate_fields(business):
                stats["translation_needed"] += 1
                stats["translation_shown"] += int(bool(translations.get(field)))
            stats["tagged_rows"] += int(bool(row.get("archive_rule_tags")))
            stats["staff_rows"] += int(code == "T07")
            stats["portraits"] += int(bool(row.get("archive_portrait")))
            stats["staff_sources"] += int(bool(row.get("archive_portrait_profile")))
            stats["record_images"] += int(bool(row.get("archive_record_image")))
            scoped = row.get("risk_scope") == "涉华"
            stats["china_records"] += int(scoped)
            stats["china_pending"] += int(row.get("risk_scope") == "待评估")
            stats["china_model_rows"] += int(scoped and bool(row.get("model_risk_assessment")))
    for kid, stats in institutions.items():
        stats["tabs"] = len(tabs_by_institution[kid])
    return institutions
