import json
from unittest.mock import patch

import analysis_provider
import local_server
from personal_keywords import match_keywords, keyword_patterns, normalize_keywords, save_keywords
import local_rank as rank


def test_source_verification_returns_literal_whitespace_and_rejects_rewrites():
    description = "Experience with AWS and\nTerraform is preferred. No cloud certification required."
    quotes = analysis_provider.verified_quotes(description, [
        "Experience with AWS and Terraform is preferred.",
        "Experience with AWS and Terraform is mandatory.",
        "cloud certification is required",
    ])
    assert quotes == ["Experience with AWS and\nTerraform is preferred."]


def test_analysis_sends_only_ad_and_keeps_cv_score_local(tmp_path):
    job = {"job_title": "Cloud Engineer", "area": "Sydney NSW"}
    description = "Requires two years of experience with AWS. Kubernetes is desirable."
    profile = "AWS\nprivate@example.com\n"
    with patch.object(analysis_provider, "extract", return_value=("Antigravity", [description])) as extract:
        result = rank.analyze(job, description, profile, "codex", tmp_path)
    extract.assert_called_once_with(tmp_path, description, "codex")
    assert result["modele"] == "Antigravity"
    assert result["score"] == rank.calculate_fit_score(job, description, profile)["score"]
    assert result["exigences_ia"] == [description]
    assert "AWS" in result["points_forts"][0]
    assert "Kubernetes" in result["points_a_verifier"][0]


def test_fallback_selects_second_provider_and_drops_invented_quotes():
    import analysis_worker

    description = "Three years of experience administering AWS is desirable."
    with patch.object(analysis_worker, "run_codex", return_value={"requirements": ["AWS is mandatory"]}), \
         patch.object(analysis_worker, "run_antigravity", return_value={"requirements": [description]}):
        result = analysis_worker.run_extraction(description, "codex")
    assert result == {"provider": "antigravity", "requirements": [description]}


def test_keyword_preferences_match_whole_terms_and_cached_description(tmp_path):
    report, jobs = tmp_path / "report.md", tmp_path / "jobs.jsonl"
    assert normalize_keywords([" Kubernetes ", "kubernetes", "Cloud  Run", "C++"]) == [
        "Kubernetes", "Cloud Run", "C++",
    ]
    assert match_keywords(keyword_patterns(["AWS", "C++"]), "Straws and C++") == ["C++"]
    save_keywords(report, ["Cloud Run"])
    job = {"job_id": "1", "job_title": "Cloud Engineer"}
    jobs.write_text(json.dumps(job), encoding="utf-8")
    report.with_suffix(".json").write_text(json.dumps({"analyses": [
        {"offre": job, "analyse": {}, "description": "Deploy with Cloud Run and Terraform."},
    ]}), encoding="utf-8")
    with patch.object(local_server, "container_running", return_value=False):
        result = local_server.state(jobs, report, 10, "analysis")
    assert result["custom_keywords"] == ["Cloud Run"]
    assert result["jobs"][0]["custom_keyword_matches"] == ["Cloud Run"]
    assert "description" not in result["jobs"][0]


def test_worker_prefers_wsl_cli_over_windows_path(tmp_path):
    import analysis_worker

    installed = tmp_path / ".local/bin/codex"
    installed.parent.mkdir(parents=True)
    installed.touch(mode=0o700)
    with patch.object(analysis_worker, "HOME", tmp_path), \
         patch.object(analysis_worker.shutil, "which", return_value="/mnt/c/npm/codex"):
        assert analysis_worker.cli("codex") == str(installed)


def test_codex_only_does_not_call_antigravity_on_error():
    import analysis_worker

    with patch.object(analysis_worker, "run_codex", side_effect=ValueError("Codex indisponible")), \
         patch.object(analysis_worker, "run_antigravity") as antigravity:
        assert analysis_worker.run_extraction("Requires experience in AWS.", analysis_provider.CODEX_ONLY) == {}
    antigravity.assert_not_called()


def test_codex_only_outage_leaves_pending_result_available_for_retry(tmp_path):
    jobs = tmp_path / "jobs.jsonl"
    report = tmp_path / "report.md"
    job = {"job_id": "in-1", "job_title": "Cloud Engineer", "source": "indeed",
           "description": "Applicants must have experience with AWS."}
    jobs.write_text(json.dumps(job), encoding="utf-8")
    with patch("sys.argv", ["local_rank", str(jobs), str(report), "--resume",
                            "--model", analysis_provider.CODEX_ONLY]), \
         patch.object(analysis_provider, "ready", return_value=True), \
         patch.object(analysis_provider, "extract", return_value=None):
        rank.main()
    result = json.loads(report.with_suffix(".json").read_text(encoding="utf-8"))
    assert not result["analyses"] and not result["echecs"]
