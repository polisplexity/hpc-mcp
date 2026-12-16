"""Reconcile a detached R job against its durable intent and Docker state."""

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from uuid import UUID

# The standalone SSH script already contains worker.py in the same namespace.
if __package__:
    from .remote_storage import hash_stream, open_storage_file
    from .worker import RESULT_VERSION, canonical, digest, require_keys, validate_manifest


REQUEST_LABEL = "org.polisplexity.hpc.request"
SCOPE_LABEL = "org.polisplexity.hpc.scope"


def read_record(path):
    return json.loads(path.read_bytes())


def valid_container_id(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def job_directory(parent, name):
    path = parent / name
    path.mkdir(mode=0o700, exist_ok=True)
    if path.is_symlink() or not path.is_dir() or path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
        raise ValueError("The job state directory must be private")
    return path


class SSHJobs:
    def __init__(self, runtime, storage, stage, receipt, persist):
        self.runtime = runtime
        self.storage = storage
        self.stage = stage
        self.receipt = receipt
        self.persist = persist
        self.scope = sha256(str(storage.root).encode()).hexdigest()[:16]

    def name(self, job_id):
        return f"polisplexity-hpc-job-{self.scope}-{UUID(job_id).hex}"

    def snapshot(self, job_id, intent, native_id=None, state="unknown"):
        return {"job_id": job_id, "native_id": native_id, "state": state,
                "manifest_sha256": intent["manifest_sha256"], "environment_id": intent["environment_id"]}

    def inspect(self, job_id, intent, native_id):
        try:
            container = json.loads(self.runtime.docker_output(
                "container", "inspect", "--format", "{{json .}}", native_id or self.name(job_id),
            ))
        except ValueError:
            return None
        labels = container["Config"]["Labels"]
        if (not valid_container_id(container["Id"])
                or (native_id and container["Id"] != native_id)
                or container["Name"] != "/" + self.name(job_id)
                or container["Image"] != intent["image_id"]
                or labels.get(REQUEST_LABEL) != job_id or labels.get(SCOPE_LABEL) != self.scope
                or container["RestartCount"] != 0):
            return None
        return container

    def cleanup(self, directory, intent, result, acknowledged):
        work = directory / "work"
        if not work.exists() or work.is_symlink():
            return
        native_id = result["native_id"]
        try:
            existing = self.runtime.docker_output("container", "ls", "--all", "--no-trunc", "--quiet",
                                                  "--filter", "id=" + native_id)
        except (OSError, ValueError):
            if not acknowledged:
                raise ValueError("Unable to confirm the original SSH container") from None
            return
        # A saved result alone cannot authorize removing a container or its files.
        if existing:
            observed = self.inspect(directory.name, intent, native_id)
            if (existing != native_id or observed is None or observed["State"]["Running"]
                    or observed["State"]["Status"] != "exited"
                    or observed["State"]["ExitCode"] != result["native_exit_code"]):
                raise ValueError("Docker state differs from the recorded SSH job")
        elif not acknowledged:
            raise ValueError("The SSH job has no confirmed container identity")
        # Keep the verified result identity after removing the comparison files.
        binding = directory / "result-checksum.json"
        if not binding.is_file():
            self.persist(binding, {"sha256": digest(canonical(result))})
        try:
            if existing:
                self.runtime.docker_output("container", "rm", native_id)
            shutil.rmtree(work)
        except (OSError, ValueError):
            # A later status call can retry cleanup after the durable receipt is read.
            pass

    def verify_terminal(self, directory, intent, native_id, result):
        """Check both fresh and saved receipts before discarding the job's working files."""
        job_id = directory.name
        receipt = result["receipt"]
        manifest = intent["manifest"]
        expected = self.snapshot(job_id, intent, native_id, receipt["status"])
        if (not valid_container_id(native_id)
                or any(result[key] != value for key, value in expected.items())
                or result["native_state"] != "exited"
                or receipt["version"] != RESULT_VERSION or receipt["profile"] != "ssh-r"
                or receipt["runtime_version"] != intent["r_version"]
                or receipt["resources"] != manifest["resources"]
                or any(receipt[key] != expected[key] for key in ("job_id", "native_id", "manifest_sha256"))):
            raise ValueError("The SSH result does not match the recorded job")

        code = result["native_exit_code"]
        missing = receipt["unavailable_outputs"]
        items = receipt["artifacts"]
        if (type(code) is not int or type(receipt["exit_code"]) is not int or code != receipt["exit_code"]
                or not isinstance(items, list) or not isinstance(missing, list)):
            raise ValueError("The SSH receipt has invalid output or exit fields")
        status = "failed" if code else "missing_outputs" if missing else "succeeded"
        if (receipt["status"] != status or (code and items)
                or sorted([item["path"] for item in items] + missing) != sorted(manifest["outputs"])):
            raise ValueError("The SSH result has inconsistent exit status or outputs")
        for item in items:
            require_keys(item, {"path", "reference", "sha256", "size_bytes"})
            if not isinstance(item["reference"], str):
                raise ValueError("Invalid SSH artifact reference")
            verified = self.storage.verify(item["reference"])
            if (type(item["size_bytes"]) is not int or item["size_bytes"] != verified["size_bytes"]
                    or item["sha256"] != verified["sha256"]):
                raise ValueError("The stored SSH artifact differs from the receipt")

        binding = directory / "result-checksum.json"
        if binding.is_file():
            if read_record(binding) != {"sha256": digest(canonical(result))}:
                raise ValueError("The SSH result changed after verification")
            return
        if code == 0:
            for name in missing:
                try:
                    with open_storage_file(directory / "work", Path(name)) as (_, size):
                        available = size <= self.storage.output_limit
                except (OSError, ValueError):
                    # The same unreadable or non-regular files are excluded by storage.store.
                    continue
                if available:
                    raise ValueError("An available SSH output was reported missing")
        # A different valid object can have a consistent reference, size and digest.
        # Compare with the named job output before trusting that triple.
        for item in items:
            expected = (item["size_bytes"], item["sha256"])
            try:
                with open_storage_file(directory / "work", Path(item["path"])) as (stream, size):
                    if size != expected[0] or hash_stream(stream, size) != expected:
                        raise ValueError("The SSH artifact differs from the original job output")
            except OSError:
                raise ValueError("Cannot verify the SSH result without its checksum or original output") from None

    def observe(self, directory, intent):
        job_id = directory.name
        manifest = intent["manifest"]
        validate_manifest(manifest, "ssh-r")
        if manifest.get("output_mode") != "reference" or digest(canonical(manifest)) != intent["manifest_sha256"]:
            raise ValueError("The SSH job manifest differs from its recorded identity")
        ack = directory / "container.json"
        native_id = None
        if ack.is_file():
            recorded = read_record(ack)
            require_keys(recorded, {"native_id"})
            native_id = recorded["native_id"]
            if not valid_container_id(native_id):
                raise ValueError("Invalid recorded SSH container identity")
        result_path = directory / "result.json"
        if result_path.is_file():
            result = read_record(result_path)
            self.verify_terminal(directory, intent, native_id or result["native_id"], result)
            self.cleanup(directory, intent, result, native_id is not None)
            return result
        result = self.snapshot(job_id, intent, native_id)
        observed = self.inspect(job_id, intent, native_id)
        if observed is None:
            return result
        state = observed["State"]
        result.update(native_id=observed["Id"], native_state=state["Status"])
        if state["Running"]:
            return {**result, "state": "active"}
        if state["Status"] != "exited" or state["StartedAt"].startswith("0001-"):
            return result
        exit_code = state["ExitCode"]
        receipt = self.receipt(
            directory / "work", intent["manifest"], "ssh-r", job_id, observed["Id"], intent["r_version"],
            state["StartedAt"], state["FinishedAt"], exit_code, False, self.storage.store,
        )
        result.update(state=receipt["status"], native_exit_code=exit_code, receipt=receipt)
        self.verify_terminal(directory, intent, observed["Id"], result)
        self.persist(result_path, result)
        self.cleanup(directory, intent, result, native_id is not None)
        return result

    def status(self, job_id):
        path = self.storage.root / "jobs" / job_id
        if path.resolve() != path or not (path / "intent.json").is_file():
            raise ValueError("Unknown SSH request ID in the configured storage profile")
        return self.observe(path, read_record(path / "intent.json"))

    def submit(self, job_id, body):
        job = body["job"]
        manifest = job["manifest"]
        if job["profile"] != "ssh-r" or manifest.get("output_mode") != "reference":
            raise ValueError("Detached SSH jobs require managed R with referenced outputs")
        identity = {
            "manifest_sha256": digest(canonical(manifest)),
            "name": body["name"],
            "environment_id": body["expected_environment_id"],
        }
        directory = job_directory(job_directory(self.storage.root, "jobs"), job_id)
        intent_path = directory / "intent.json"
        if intent_path.is_file():
            intent = read_record(intent_path)
            if any(intent[key] != value for key, value in identity.items()):
                raise ValueError("This request ID is bound to a different job or environment")
            return self.observe(directory, intent)
        selection = self.runtime.select(body["lock"])
        if selection["route"] != "docker" or selection["environment_id"] != identity["environment_id"]:
            raise ValueError("Prepare the approved Docker R environment before submitting")
        if self.runtime.docker_output("container", "ls", "--quiet", "--filter", f"label={SCOPE_LABEL}={self.scope}"):
            raise ValueError("This storage profile already has an active detached job")
        work = directory / "work"
        if work.exists():
            if work.is_symlink():
                raise ValueError("The job work directory must be private")
            shutil.rmtree(work)
        with TemporaryDirectory(prefix=".stage-", dir=directory) as staging:
            self.stage(Path(staging), manifest, job["files"], self.storage.stage, profile="ssh-r")
            Path(staging).rename(work)
        intent = {**identity, "manifest": manifest, "image_id": selection["image_id"],
                  "r_version": selection["r_version"]}
        # A retry after this point reconciles Docker state and never repeats container start.
        self.persist(intent_path, intent)
        try:
            native_id = self.runtime.create_container(
                selection, work, manifest, self.runtime.output_limit, self.name(job_id),
                labels=("--label", f"{REQUEST_LABEL}={job_id}", "--label", f"{SCOPE_LABEL}={self.scope}"), detached=True,
            )
            self.persist(directory / "container.json", {"native_id": native_id})
            if self.inspect(job_id, intent, native_id) is None:
                return self.snapshot(job_id, intent, native_id)
            self.runtime.docker_output("container", "start", native_id)
        except ValueError:
            return self.observe(directory, intent)
        return self.snapshot(job_id, intent, native_id, "submitted")
