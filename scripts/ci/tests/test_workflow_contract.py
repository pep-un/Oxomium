"""Check workflow graph, triggers, permissions and pinned action contracts."""
from pathlib import Path
import re
import subprocess
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[3]
WORKFLOWS = ROOT / ".github" / "workflows"
ACTIONS = ROOT / ".github" / "actions"
PUBLISH_GATE = {"python_versions", "django", "pylint", "sonar", "docker_lint",
                "deployment_tests", "check_version", "docker_build", "docker_test",
                "docker_scan", "checksums"}


def load(path):
    """Parse ordinary YAML without constructing custom objects."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def triggers(workflow):
    """PyYAML uses YAML 1.1 and interprets the key on as true."""
    return workflow.get("on", workflow.get(True))


def needs(job):
    """Normalize scalar and array needs."""
    required = job.get("needs", [])
    return {required} if isinstance(required, str) else set(required)


class WorkflowContractTests(unittest.TestCase):
    """Protect the approved event and graph contracts."""

    def setUp(self):
        self.workflows = {path.stem: load(path) for path in WORKFLOWS.glob("*.yml")}

    def test_exact_entrypoints_and_events(self):
        expected_names = {"validate-push": "Validate Push", "validate-pr": "Validate Pull Request",
                          "validate-develop": "Validate Develop", "release": "Release",
                          "deploy-demo": "Deploy Demo", "publish-dev-image": "Publish Development Image"}
        self.assertEqual(set(self.workflows), set(expected_names))
        for file, name in expected_names.items():
            self.assertEqual(self.workflows[file]["name"], name)
            if file != "deploy-demo":
                self.assertIn("run-name", self.workflows[file])
        self.assertEqual(triggers(self.workflows["validate-push"]),
                         {"push": {"branches-ignore": ["main", "develop"]}})
        self.assertEqual(triggers(self.workflows["validate-pr"]),
                         {"pull_request": {"branches": ["main", "develop"]}})
        for file, branch in (("validate-develop", "develop"), ("release", "main")):
            self.assertEqual(triggers(self.workflows[file]),
                             {"push": {"branches": [branch]}, "workflow_dispatch": None})
            self.assertFalse(self.workflows[file]["concurrency"]["cancel-in-progress"])
            self.assertEqual(self.workflows[file]["concurrency"]["queue"], "max")
        self.assertEqual(set(triggers(self.workflows["deploy-demo"])), {"workflow_call"})
        self.assertEqual(set(triggers(self.workflows["publish-dev-image"])), {"workflow_dispatch"})

    def test_required_contexts(self):
        jobs = self.workflows["validate-pr"]["jobs"]
        self.assertEqual(len(jobs), 10)
        expression = "$" + "{{ matrix.python-version }}"
        self.assertEqual(jobs["django"]["name"], f"Django (Python {expression})")
        self.assertEqual(jobs["pylint"]["name"], f"Pylint (Python {expression})")
        self.assertEqual(jobs["dependency_check"]["name"], "DependencyCheck")
        for job in ("django", "pylint"):
            self.assertFalse(jobs[job]["strategy"]["fail-fast"])
            self.assertEqual(jobs[job]["strategy"]["max-parallel"], 4)

    def test_release_gates(self):
        jobs = self.workflows["release"]["jobs"]
        self.assertEqual(len(jobs), 17)
        self.assertEqual(needs(jobs["publish_image"]), PUBLISH_GATE)
        for job in ("publish_image", "publish_release", "deploy_demo"):
            condition = jobs[job]["if"]
            self.assertIn("success()", condition)
            self.assertIn("needs.check_version.outputs.publish == 'true'", condition)
            self.assertNotIn("always()", condition)
        self.assertEqual(needs(jobs["docker_build"]), {"check_version"})
        self.assertNotIn("publish", jobs["docker_build"].get("if", ""))
        self.assertEqual(needs(jobs["docker_test"]), {"docker_build"})
        self.assertEqual(needs(jobs["docker_scan"]), {"docker_build"})
        self.assertIn("docker_scan", needs(jobs["checksums"]))
        self.assertIn("publish_image", needs(jobs["publish_release"]))
        self.assertIn("publish_release", needs(jobs["deploy_demo"]))
        self.assertEqual(jobs["publish_release"]["permissions"], {"contents": "write"})
        for name, job in jobs.items():
            if name != "publish_release":
                self.assertNotIn("write", job.get("permissions", {}).values())
        for job in ("python_versions", "sonar", "check_version", "docker_lint", "deployment_tests"):
            self.assertIn("refs/heads/main", jobs[job]["if"])

    def test_develop_never_publishes(self):
        jobs = self.workflows["validate-develop"]["jobs"]
        self.assertEqual(set(jobs), {"python_versions", "django", "pylint", "docker_lint",
                         "deployment_tests", "docker_build", "docker_test", "docker_scan"})
        for job in ("python_versions", "docker_lint", "deployment_tests", "docker_build"):
            self.assertIn("refs/heads/develop", jobs[job]["if"])
        self.assertNotIn("secrets.", (WORKFLOWS / "validate-develop.yml").read_text(encoding="utf-8"))

    def test_graph_and_direct_output_dependencies(self):
        for workflow in self.workflows.values():
            jobs = workflow["jobs"]
            for name, job in jobs.items():
                with self.subTest(workflow=workflow["name"], job=name):
                    self.assertTrue(needs(job) <= set(jobs) - {name})
                    referenced = set(re.findall(r"needs\.([a-z_]+)\.", str(job)))
                    self.assertTrue(referenced <= needs(job),
                                    f"Missing direct needs: {referenced - needs(job)}")
            done = set()
            while len(done) < len(jobs):
                ready = {name for name, job in jobs.items() if needs(job) <= done} - done
                self.assertTrue(ready, "Workflow graph has a dependency cycle")
                done.update(ready)

    def test_action_pins_and_local_paths(self):
        documents = [*WORKFLOWS.glob("*.yml"), *ACTIONS.glob("*/action.yml")]
        for path in documents:
            with self.subTest(path=path):
                data = load(path)
                jobs = data.get("jobs", {"action": data.get("runs", {})})
                for job in jobs.values():
                    for step in [job, *job.get("steps", [])]:
                        uses = step.get("uses")
                        if uses:
                            if uses.startswith("./"):
                                local = ROOT / uses[2:]
                                self.assertTrue(local.is_file() or (local / "action.yml").is_file())
                            else:
                                self.assertRegex(uses, r"@[a-f0-9]{40}$")
                        if "run" in step and path.parent.parent == ACTIONS:
                            self.assertIn("shell", step)

    def test_shell_syntax(self):
        for script in (ROOT / "scripts" / "ci").glob("*.sh"):
            subprocess.run(["bash", "-n", str(script)], check=True)
