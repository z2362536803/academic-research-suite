#!/usr/bin/env python3
"""Pinned Imbad0202/academic-research-skills v3.24.5 closure manifest (read-only)."""

from __future__ import annotations

SCHEMA_VERSION = 1

UPSTREAM_META: dict[str, str] = {
    "repo_url": "https://github.com/Imbad0202/academic-research-skills",
    "tag": "v3.24.5",
    "commit": "74453f859a4625954e5d2a7dd30c5d716842d060",
    "release_date": "2026-11-26",
    "author": "Cheng-I Wu (Imbad0202)",
    "orcid": "https://orcid.org/0009-0008-9523-0103",
    "zenodo_doi": "10.5281/zenodo.20696614",
    "copyright": "Copyright (c) 2026 Cheng-I Wu",
    "license_spdx": "CC-BY-NC-4.0",
    "license_url": "https://creativecommons.org/licenses/by-nc/4.0/",
}

STORAGE_META: dict[str, str] = {
    "default_relative_dir": ".upstream/academic-research-skills",
    "default_absolute_dir": r"D:\multiple-academic\.upstream\academic-research-skills",
    "env_var": "ARS_UPSTREAM_DIR",
    "sparse_checkout_mode": "no-cone-exact",
}

EXCLUDED_UPSTREAM_SKILLS: tuple[str, ...] = ("academic-pipeline",)

COMPLIANCE_FILES: tuple[str, ...] = (
    "LICENSE",
    "NOTICE.md",
    "CITATION.cff",
    ".claude-plugin/plugin.json",
    "MODE_REGISTRY.md",
)

SHARED_FILES: tuple[str, ...] = (
    "shared/mode_spectrum.md",
    "shared/ground_truth_isolation_pattern.md",
    "shared/output_language_pair.md",
)

BRIDGE_SKILLS: dict[str, dict[str, object]] = {
    "ars-deep-research": {
        "upstream_skill": "deep-research",
        "allowed_modes": [
            "socratic",
            "quick",
            "lit-review",
            "three-way-scan",
            "review",
            "full",
            "fact-check-advisory",
        ],
        "forbidden_modes": [
            "systematic-review-auto-search",
            "cross-model-verification",
        ],
        "closure_files": [
            "deep-research/SKILL.md",
            "deep-research/references/mode_selection_guide.md",
            "deep-research/references/socratic_mode_protocol.md",
            "deep-research/references/socratic_questioning_framework.md",
            "deep-research/references/methodology_patterns.md",
            "deep-research/references/source_quality_hierarchy.md",
            "deep-research/references/argumentation_reasoning_framework.md",
            "deep-research/templates/literature_matrix_template.md",
            "deep-research/templates/research_brief_template.md",
        ],
    },
    "ars-sr-screener": {
        "upstream_skill": "sr-screener",
        "allowed_modes": [
            "protocol",
            "quick",
        ],
        "forbidden_modes": [
            "pilot",
            "ta-screen",
            "ft-screen",
            "adjudicate",
            "audit",
            "report-batch",
        ],
        "closure_files": [
            "sr-screener/SKILL.md",
            "sr-screener/references/decision_rules.md",
            "sr-screener/references/protocol_template.md",
            "sr-screener/references/reporting_and_handoff.md",
            "sr-screener/examples/quick_screen_example.md",
            "sr-screener/templates/prompts.md",
        ],
    },
    "ars-academic-paper": {
        "upstream_skill": "academic-paper",
        "allowed_modes": [
            "plan",
            "outline-only",
            "full",
            "revision-coach",
            "revision",
            "rebuttal-audit",
            "abstract-only",
            "lit-review",
            "format-convert",
            "disclosure",
            "citation-check-advisory",
        ],
        "forbidden_modes": [
            "auto-citation-verification",
            "auto-draft-rewrite-without-consent",
        ],
        "closure_files": [
            "academic-paper/SKILL.md",
            "academic-paper/references/mode_selection_guide.md",
            "academic-paper/references/plan_mode_protocol.md",
            "academic-paper/references/paper_structure_patterns.md",
            "academic-paper/references/academic_writing_style.md",
            "academic-paper/references/writing_quality_check.md",
            "academic-paper/references/abstract_writing_guide.md",
            "academic-paper/references/disclosure_mode_protocol.md",
            "academic-paper/templates/imrad_template.md",
            "academic-paper/templates/revision_tracking_template.md",
        ],
    },
    "ars-paper-reviewer": {
        "upstream_skill": "academic-paper-reviewer",
        "allowed_modes": [
            "quick",
            "methodology-focus",
            "full",
            "re-review",
            "guided",
        ],
        "forbidden_modes": [
            "calibration",
            "cross-model-reviewer",
            "panel-script-verification",
        ],
        "closure_files": [
            "academic-paper-reviewer/SKILL.md",
            "academic-paper-reviewer/references/review_criteria_framework.md",
            "academic-paper-reviewer/references/quality_rubrics.md",
            "academic-paper-reviewer/references/editorial_decision_standards.md",
            "academic-paper-reviewer/references/re_review_mode_protocol.md",
            "academic-paper-reviewer/references/guided_mode_protocol.md",
            "academic-paper-reviewer/references/statistical_reporting_standards.md",
            "academic-paper-reviewer/templates/peer_review_report_template.md",
            "academic-paper-reviewer/templates/revision_response_template.md",
        ],
    },
}

CLOSURE_FILES: tuple[tuple[str, int, str], ...] = (
    ("LICENSE", 19584, "b3848009d12a173f549ef98d9ee486e64459e8eb5d9f895bff53782b4aa86d7c"),
    ("NOTICE.md", 942, "4f8eb1306c01b419baeff7f66d96ea3bd46076436406954c7eff21fb2e0003f1"),
    ("CITATION.cff", 1462, "26568591ef6da63ed6d948553303bab3cca064269627fcd1d824b65e390a5604"),
    (".claude-plugin/plugin.json", 1119, "4b61670e17cf8d2e6f38fad617bd1f0c1c06d01acbf47217ebce225c22d9a9f2"),
    ("MODE_REGISTRY.md", 6818, "52bf267acd758a8c7d537d1f6cd8f31e6cc18c0e008452809f3454e748690e1b"),
    ("deep-research/SKILL.md", 52540, "d4b056eab3bb520bf7a45aeb3cf16260b532e0d99cec414d9ed9085b1f470948"),
    ("deep-research/references/mode_selection_guide.md", 18097, "f54108c5fd0e2d05aef8c76521a62118cf4f04e8b8b8323728a39b78e04ba323"),
    ("deep-research/references/socratic_mode_protocol.md", 5626, "a3115b067af0962dbb32bbf8eac08511083be32c200c407f3f87714221c1415b"),
    ("deep-research/references/socratic_questioning_framework.md", 11706, "787043b082ba4d284036173ca53e9fd72031ad96f8ec31b7004e2542cf4db132"),
    ("deep-research/references/methodology_patterns.md", 17382, "001c4583652ba4f03d8f2195991b5982bfecbb8725e7e3cdead84db0444d978d"),
    ("deep-research/references/source_quality_hierarchy.md", 10351, "16fd63d6a97d8c31b60ee66cb1268c3b078ff7f8eec9487177229be5cb39f92b"),
    ("deep-research/references/argumentation_reasoning_framework.md", 4000, "09fe0ee5924717119e28452544c59f28a771dfd47ffcafa8ca3b62108432a0e8"),
    ("deep-research/templates/literature_matrix_template.md", 3779, "e7427a4ae9db6d45fd82765b886c47bf2bde406ebe037fd105bcb20409d63b91"),
    ("deep-research/templates/research_brief_template.md", 2175, "6a6e5995d0c610e2a7c78c3a81a835414b53a1bd9618b31fe61949431a1061f3"),
    ("sr-screener/SKILL.md", 33893, "6bab01023c6a4b6534a5ba904511c60f1212416ce3f51be36c73486059ad4789"),
    ("sr-screener/references/decision_rules.md", 6180, "c22b5e31a2bb5866d943c6cee2bf10292f303c2fe2418f451bd37d6e4996964e"),
    ("sr-screener/references/protocol_template.md", 5661, "8118ca59489c029b5a8b2239fe223e224b14c1fb5234aa36e02041d211503ff0"),
    ("sr-screener/references/reporting_and_handoff.md", 5288, "8c6120722ad91418f29e1f17642b1459843f3e427f3a621cf93da57f7c7d1c23"),
    ("sr-screener/examples/quick_screen_example.md", 3089, "e29bc96910157d22812eae77a74891b643bd8ef4a684342761ba9293d29d6bb5"),
    ("sr-screener/templates/prompts.md", 6858, "6b8258314e3972a4bc06504b3163faf346312b8a12175816efa4289a76d13f6d"),
    ("academic-paper/SKILL.md", 71403, "7cae675b3f7bc6bcc2207aad29bc5cb2c59f962e96026db956fd4f032d542192"),
    ("academic-paper/references/mode_selection_guide.md", 18437, "6b65a862efb0d4a778ab3073f160b48289bca221200fa3853a60646add436ed8"),
    ("academic-paper/references/plan_mode_protocol.md", 6820, "1523e6f4e1a89a731f27af9f697f436f786a92a96c9b22757e434fb63d4f285a"),
    ("academic-paper/references/paper_structure_patterns.md", 8576, "cc8d8dafe3b91b817a3d3376338ab3ec9159f95788178f1c8e320756b23d9489"),
    ("academic-paper/references/academic_writing_style.md", 7757, "3feed99c7fb59ac625168a39fced4d8093a3631d1c3b967adc6566f07a24c399"),
    ("academic-paper/references/writing_quality_check.md", 13302, "7612d8e88b7b2fa1b3ee4280c9dbc113b51688d6ee3a7d21bec8fadab2d0f52c"),
    ("academic-paper/references/abstract_writing_guide.md", 12841, "e9f72480d357274e5510e498d1dbec2af734f8ff2d6f9afbebecd7a63ba247fb"),
    ("academic-paper/references/disclosure_mode_protocol.md", 55175, "0ea4bb57c5702ab660a1ae823d1f057419b945688df12e3356653b6dba0b138f"),
    ("academic-paper/templates/imrad_template.md", 4544, "73b78dc2715ea0f5b04aaebbfa00729df3d09815b77107c057bbb01400dd98b2"),
    ("academic-paper/templates/revision_tracking_template.md", 10421, "0eb0b6ca2b2da6de3ada949d650ce86db9506437f75c17b659c78f4179be4521"),
    ("academic-paper-reviewer/SKILL.md", 55732, "f65faaf1414f95c729307af7604ef253bb93ccf80484af61bc9f390b68141bd6"),
    ("academic-paper-reviewer/references/review_criteria_framework.md", 6335, "6af77dc4a0b86c84dd3b1b7c9849294deb869899c9d82ff100816aca7c1eead9"),
    ("academic-paper-reviewer/references/quality_rubrics.md", 6400, "7335aa653d3573a323d9de522b0bc98f3230b7c639b673fc812fa46d607e01e1"),
    ("academic-paper-reviewer/references/editorial_decision_standards.md", 13142, "88e186e8d743ee40a83842ab2f00f442cd23de417e7e3ba0a7b9b8b5dc91e76d"),
    ("academic-paper-reviewer/references/re_review_mode_protocol.md", 53287, "cc31aa7ee8011b2f824673041334001a8cd458b724749230d9a51e1b1d443d02"),
    ("academic-paper-reviewer/references/guided_mode_protocol.md", 2036, "0f5ca4d432a4e10ba5c404c0e3cffc823513c3d2de2bab50996ea200579f6297"),
    ("academic-paper-reviewer/references/statistical_reporting_standards.md", 30511, "cfab6520a3d758a94dd165e74cdfee5dbe4e66fdb8f9590462ce94bd77eb93f0"),
    ("academic-paper-reviewer/templates/peer_review_report_template.md", 15184, "5da1f9d24d6e321cec5f38c13fa03fe23b9363b1842cb0d8111c5e39a810c7d1"),
    ("academic-paper-reviewer/templates/revision_response_template.md", 7595, "ccac360301149a0805f24b23340193ca39b62907ce9d8279c07de5eae55885a4"),
    ("shared/mode_spectrum.md", 5292, "a4b040d33f2e3afc182fcde8db059a534811f6ce4b16a2e67001e49845f21da3"),
    ("shared/ground_truth_isolation_pattern.md", 16356, "737b1da4769e65a9a691f951c5b12dfabf1c3e5cdfb4073b6f29bf46e428cd88"),
    ("shared/output_language_pair.md", 7870, "d0fd4a76c56609c9c03ae51e5a55cd932dc29fc2ff5dc957eb211da47cd2e705"),
)


def to_lock_dict() -> dict[str, object]:
    """Return a JSON-compatible lock dictionary matching upstream_ars_lock.json."""
    return {
        "schema_version": SCHEMA_VERSION,
        "upstream": dict(UPSTREAM_META),
        "storage": dict(STORAGE_META),
        "excluded_upstream_skills": list(EXCLUDED_UPSTREAM_SKILLS),
        "compliance_files": list(COMPLIANCE_FILES),
        "shared_files": list(SHARED_FILES),
        "bridge_skills": {
            slug: {
                "upstream_skill": str(cfg["upstream_skill"]),
                "allowed_modes": list(cfg["allowed_modes"]),  # type: ignore[arg-type]
                "forbidden_modes": list(cfg["forbidden_modes"]),  # type: ignore[arg-type]
                "closure_files": list(cfg["closure_files"]),  # type: ignore[arg-type]
            }
            for slug, cfg in BRIDGE_SKILLS.items()
        },
        "files": [
            {"path": rel_path, "bytes": size, "sha256": digest}
            for rel_path, size, digest in CLOSURE_FILES
        ],
    }
