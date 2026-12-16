"""Run local HPC checks and replay the archived MCP evidence on Linux."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic
import unittest


ROOT = Path(__file__).resolve().parents[1]
REQUIRED_TESTS = {
    "test_receipts.ReceiptTests.test_false_success",
    "test_receipts.ReceiptTests.test_digest_still_required",
    "test_receipts.ReceiptTests.test_invalid_outcomes",
    "test_ssh_results.RecoveryTests.test_contradictory_receipts",
    "test_ssh_results.RecoveryTests.test_pending_and_completed",
    "test_ssh_saved.SavedJobTests.test_recover_once",
    "test_ssh_saved.SavedJobTests.test_saved_result_must_match_intent",
    "test_ssh_saved.SavedJobTests.test_inconsistent_saved_outputs",
    "test_ssh_saved.SavedJobTests.test_unavailable_object_preserves_work",
    "test_ssh_saved.SavedJobTests.test_existing_container_must_confirm_the_saved_exit",
    "test_ssh_saved.SavedJobTests.test_standalone_source_after_cleanup",
    "test_ssh_saved.SavedJobTests.test_complete_artifact_swap_preserves_original_output",
    "test_ssh_saved.SavedJobTests.test_complete_artifact_swap_after_cleanup",
    "test_ssh_saved.SavedJobTests.test_false_absence_preserves_original_output",
    "test_ssh_saved.SavedJobTests.test_oversized_output_is_unavailable",
    "test_ssh_saved.SavedJobTests.test_changed_working_output_is_not_removed",
    "test_ssh_saved.SavedJobTests.test_checksum_write_failure_preserves_work",
    "test_ssh_saved.SavedJobTests.test_missing_checksum_and_original_cannot_prove_ownership",
    "test_slurm_recovery.SlurmRecoveryTests.test_matching_replacements_cannot_override_intent",
    "test_slurm_recovery.SlurmRecoveryTests.test_runner_refuses_changed_manifest_before_execution",
    "test_slurm_recovery.SlurmRecoveryTests.test_lost_reply_and_late_accounting",
    "test_slurm_recovery.SlurmRecoveryTests.test_conflicting_observations_stay_unknown",
    "test_slurm_recovery.SlurmRecoveryTests.test_terminal_accounting_while_still_in_queue",
    "test_slurm_recovery.SlurmRecoveryTests.test_cancelled_without_receipt",
    "test_slurm_recovery.SlurmRecoveryTests.test_unregistered_request_never_contacts_scheduler",
    "test_slurm_lifecycle.SlurmLifecycleTests.test_concurrent_submit_and_conflict",
    "test_slurm_lifecycle.SlurmLifecycleTests.test_before_submit_intent_allows_retry",
    "test_slurm_lifecycle.SlurmLifecycleTests.test_after_submit_intent_stays_unknown",
    "test_slurm_lifecycle.SlurmLifecycleTests.test_lost_submit_ack_recovers_by_name",
    "test_slurm_lifecycle.SlurmLifecycleTests.test_concurrent_cancel_leaves_other_job_running",
    "test_slurm_lifecycle.SlurmLifecycleTests.test_cancel_requires_exact_live_match",
    "test_slurm_lifecycle.SlurmLifecycleTests.test_interruption_before_cancel_intent_allows_retry",
    "test_slurm_lifecycle.SlurmLifecycleTests.test_interruption_after_cancel_intent_only_polls",
    "test_slurm_lifecycle.SlurmLifecycleTests.test_lost_cancel_response",
    "test_slurm_lifecycle.SlurmLifecycleTests.test_lost_cancel_ack",
    "test_slurm_lifecycle.SlurmLifecycleTests.test_unconfirmed_cancel_never_switches_allocations",
    "test_slurm_lifecycle.SlurmLifecycleTests.test_cancel_never_started",
    "test_slurm_lifecycle.SlurmLifecycleTests.test_nonzero_cancel_does_not_confirm_or_repeat_dispatch",
    "test_slurm_lifecycle.SlurmLifecycleTests.test_conflicting_cancel_ack_stays_unknown",
    "test_file_integrity.FileIntegrityTests.test_corrupt_store_or_destination_is_not_replaced",
    "test_file_integrity.FileIntegrityTests.test_duplicate_publications_preserve_valid_files",
    "test_file_integrity.FileIntegrityTests.test_failed_transfers_preserve_valid_downloads",
    "test_file_integrity.FileIntegrityTests.test_incomplete_jobs_publish_no_references",
    "test_file_integrity.FileIntegrityTests.test_inline_input_and_output_limits",
    "test_file_integrity.FileIntegrityTests.test_interrupted_copies_leave_no_partial_files",
    "test_file_integrity.FileIntegrityTests.test_invalid_node_input_never_appears_at_destination",
    "test_file_integrity.FileIntegrityTests.test_invalid_verification_metadata",
    "test_file_integrity.FileIntegrityTests.test_one_byte_above_reference_limit",
    "test_file_integrity.FileIntegrityTests.test_receipt_rejects_invalid_inline_sizes",
    "test_file_integrity.FileIntegrityTests.test_stage_store_verify_and_fetch_at_limits",
    "test_file_integrity.FileIntegrityTests.test_staging_preserves_an_existing_input",
    "test_contract.ContractTests.test_profile_boundaries",
    "test_contract.ContractTests.test_advertised_tool_arguments",
    "test_contract.ContractTests.test_job_accepts_only_feasible_resource_combinations",
    "test_contract.ContractTests.test_profile_specific_references",
    "test_contract.ContractTests.test_receipt_diagnostics_and_scheduler_states",
    "test_contract.ContractTests.test_archived_v1_receipts",
    "test_slurm_recovery.SlurmRecoveryTests.test_absent_evidence_and_scheduler_outage",
    "test_peak_demand.PeakDemandTests.test_altered_input_rejected_before_execution",
    "test_peak_demand.PeakDemandTests.test_duplicate_or_incomplete_launch_is_rejected",
    "test_peak_demand.PeakDemandTests.test_offline_suite_includes_recovery",
    "test_source_package.SourcePackageTests.test_archive_matches_public_sources",
    "test_source_package.SourcePackageTests.test_unsafe_and_missing_paths",
    "test_source_package.SourcePackageTests.test_invalid_lists_never_publish",
}
EMPTY_TRACE_ERROR = "Agent receipt rejected: Missing prepare, submit or status tool evidence"


class OfflineResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.passed = set()

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed.add(test.id())


def check_tests():
    suite = unittest.TestLoader().discover(str(ROOT / "tests"))
    result = unittest.TextTestRunner(resultclass=OfflineResult).run(suite)
    if not result.wasSuccessful():
        raise RuntimeError("Unit tests failed")
    missing = REQUIRED_TESTS - result.passed
    if missing:
        raise RuntimeError("Required tests did not pass: " + ", ".join(sorted(missing)))
    return {"tests_run": result.testsRun, "skipped": len(result.skipped)}


def commands():
    yield "local", "inventory", ["tools/validate_inventory.py"]
    yield "local", "cpu_native", ["cases/cimat-guanajuato/run_cpu_pilot.py"]
    yield "local", "cpu_mcp", ["cases/cimat-guanajuato/check_fixture_mcp.py"]
    yield "local", "portable_cli_mcp", ["-m", "tools.check_portable_job"]
    yield "simulated_slurm", "peak_demand", ["-m", "tools.check_peak_demand"]

    folder = ROOT / "cases/portable-python/evidence"
    answer = folder / "hermes-agent-20261123.json"
    request_id = json.loads(answer.read_bytes())["verified"]["request_id"]
    receipt = ["-m", "tools.verify_agent_receipt", "--answer", answer, "--request-id", request_id, "--trace"]
    yield "replay", "agent_receipt", [*receipt, folder / "hermes-agent-mcp-20261123.jsonl"]
    yield "negative", "empty_trace", [*receipt, os.devnull]
    for name, stem, flag in (
        ("cancel", "mpi-cancel", "--run"),
        ("copper_sweep", "copper-sweep", "--record"),
    ):
        path = ROOT / f"cases/mpi-copper/evidence/cimat-hermes-{stem}-20261124"
        record = path.with_suffix(".json")
        yield "replay", name, [
            "-m", f"tools.verify_agent_{name}", "--trace", path.with_suffix(".jsonl"),
            "--answer", record, flag, record,
        ]

    for name, case, evidence in (
        ("environment", "ssh-environment", "hermes"),
        ("r", "ssh-r-environment", "hermes"),
        ("r_storage", "ssh-r-environment", "storage"),
        ("r_download", "ssh-r-environment", "download"),
        ("ssh_recovery", "ssh-r-environment", "recovery"),
    ):
        directory = ROOT / f"cases/{case}/evidence/cimat-{evidence}-20261124"
        yield "replay", name, ["-m", f"tools.run_hermes_{name}", "--verify-only", "--output", directory]


def run_check(scope, args):
    env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL", "TMPDIR") if key in os.environ}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    result = subprocess.run(
        [sys.executable, "-B", *args], cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=120,
    )
    if scope == "negative":
        if result.returncode != 1 or result.stderr.strip() != EMPTY_TRACE_ERROR:
            raise RuntimeError(f"Expected a missing-evidence rejection, got {result.returncode}: {result.stderr}")
    elif result.returncode:
        raise RuntimeError(f"Exit {result.returncode}: {result.stderr or result.stdout}")


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    started = monotonic()
    checks = []
    name = "unit_tests"
    try:
        tests = check_tests()
        checks.append({"scope": "unit", "name": name, **tests})
        name = "load_evidence"
        for scope, name, args in list(commands()):
            print(f"Checking {scope}/{name}", file=sys.stderr, flush=True)
            run_check(scope, args)
            checks.append({"scope": scope, "name": name})
    except (OSError, ValueError, KeyError, ImportError, RuntimeError, subprocess.SubprocessError) as error:
        print(json.dumps({"passed": False, "failed_check": name, "error": str(error), "completed": checks}))
        return 1
    print(json.dumps({"passed": True, "seconds": round(monotonic() - started, 3), "completed": checks}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
