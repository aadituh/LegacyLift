"""Approve, decline, and restore keep the convert draft and feed verify."""

from legacylift.models import (
    ConvertedProjectFile,
    FileReview,
    LineFinding,
    ReviewAction,
    RunKind,
    RunStatus,
)
from legacylift.services.projects import ProjectService


def _seed(service: ProjectService):
    project = service.create_project("Hello")
    draft = ConvertedProjectFile(
        source_file_id="1",
        source_name="hello.cbl",
        python_name="hello.py",
        program_name="HELLO",
        python="print(1)\nprint(2)\nprint(3)\n",
        notes=["Line 2: kept"],
        status=RunStatus.REVIEW_REQUIRED,
    )
    service._save_run(project, RunKind.CONVERT, RunStatus.REVIEW_REQUIRED, [draft])
    service._save_run(
        project,
        RunKind.AI_REVIEW,
        RunStatus.CONCERNS,
        reviews=[
            FileReview(
                source_name="hello.cbl",
                python_name="hello.py",
                concerns=[
                    LineFinding(
                        cobol_lines=[11],
                        python_lines=[2],
                        detail="Add the fee.",
                        suggestion="print(fee)",
                    ),
                    LineFinding(
                        cobol_lines=[12],
                        python_lines=[3],
                        detail="Leave this line.",
                        suggestion="print(skip)",
                    ),
                    LineFinding(
                        cobol_lines=[13],
                        python_lines=[1],
                        detail="No safe fix.",
                    ),
                ],
            )
        ],
    )
    return project, draft.python


def test_approve_reindents_suggestion_to_match_replaced_lines(tmp_path):
    from legacylift.storage import ProjectStore

    service = ProjectService(ProjectStore(tmp_path, max_projects=10))
    project = service.create_project("Indent")
    draft = ConvertedProjectFile(
        source_file_id="1",
        source_name="main.cbl",
        python_name="main.py",
        program_name="MAIN",
        python="def run():\n    while True:\n        pass\n",
        notes=["Line 3: loop"],
        status=RunStatus.REVIEW_REQUIRED,
    )
    service._save_run(project, RunKind.CONVERT, RunStatus.REVIEW_REQUIRED, [draft])
    service._save_run(
        project,
        RunKind.AI_REVIEW,
        RunStatus.CONCERNS,
        reviews=[
            FileReview(
                source_name="main.cbl",
                python_name="main.py",
                concerns=[
                    LineFinding(
                        cobol_lines=[3],
                        python_lines=[3],
                        detail="Use a for loop.",
                        suggestion="for line in lines:\n    handle(line)",
                    )
                ],
            )
        ],
    )
    run = service.decide(project, [_choice("main.py", [3], ReviewAction.APPROVE)])
    assert (
        run.files[0].python
        == "def run():\n    while True:\n        for line in lines:\n            handle(line)\n"
    )


def test_approve_replaces_one_line_and_leaves_the_convert_draft(tmp_path):
    from legacylift.storage import ProjectStore

    service = ProjectService(ProjectStore(tmp_path, max_projects=10))
    project, original = _seed(service)
    run = service.decide(
        project,
        [
            _choice("hello.py", [2], ReviewAction.APPROVE),
            _choice("hello.py", [3], ReviewAction.DECLINE),
        ],
    )
    assert run.kind == RunKind.HUMAN_REVIEW
    assert run.files[0].python == "print(1)\nprint(fee)\nprint(3)\n"
    assert "print(skip)" not in run.files[0].python
    assert run.files[0].notes == ["Line 2: kept"]
    assert run.decisions[0].suggestion == "print(fee)"
    assert run.decisions[1].decision == ReviewAction.DECLINE
    assert run.decisions[1].suggestion is None
    convert = next(item for item in project.runs if item.kind == RunKind.CONVERT)
    assert convert.files[0].python == original


def test_approve_rejects_a_concern_with_no_suggestion(tmp_path):
    import pytest

    from legacylift.errors import InvalidInputError
    from legacylift.storage import ProjectStore

    service = ProjectService(ProjectStore(tmp_path, max_projects=10))
    project, _original = _seed(service)
    with pytest.raises(InvalidInputError, match="no safe replacement"):
        service.decide(project, [_choice("hello.py", [1], ReviewAction.APPROVE)])


def test_approve_rejects_a_line_outside_the_file(tmp_path):
    import pytest

    from legacylift.errors import InvalidInputError
    from legacylift.storage import ProjectStore

    service = ProjectService(ProjectStore(tmp_path, max_projects=10))
    project = service.create_project("Hello")
    service._save_run(
        project,
        RunKind.CONVERT,
        RunStatus.DRAFT,
        [
            ConvertedProjectFile(
                source_file_id="1",
                source_name="hello.cbl",
                python_name="hello.py",
                program_name="HELLO",
                python="print(1)\n",
                notes=[],
                status=RunStatus.DRAFT,
            )
        ],
    )
    service._save_run(
        project,
        RunKind.AI_REVIEW,
        RunStatus.CONCERNS,
        reviews=[
            FileReview(
                source_name="hello.cbl",
                python_name="hello.py",
                concerns=[
                    LineFinding(
                        python_lines=[9],
                        detail="Past the end.",
                        suggestion="print(9)",
                    )
                ],
            )
        ],
    )
    with pytest.raises(InvalidInputError, match="outside the file"):
        service.decide(project, [_choice("hello.py", [9], ReviewAction.APPROVE)])
    assert [run.kind for run in project.runs] == [RunKind.CONVERT, RunKind.AI_REVIEW]


def test_sequential_decide_keeps_prior_approvals_when_a_call_omits_them(tmp_path):
    from legacylift.storage import ProjectStore

    service = ProjectService(ProjectStore(tmp_path, max_projects=10))
    project, _original = _seed(service)
    service.decide(project, [_choice("hello.py", [2], ReviewAction.APPROVE)])
    run = service.decide(project, [_choice("hello.py", [3], ReviewAction.APPROVE)])
    assert run.files[0].python == "print(1)\nprint(fee)\nprint(skip)\n"
    assert len(run.decisions) == 2
    assert run.decisions[0].decision == ReviewAction.APPROVE
    assert run.decisions[1].decision == ReviewAction.APPROVE


def test_restore_puts_the_draft_back(tmp_path):
    from legacylift.storage import ProjectStore

    service = ProjectService(ProjectStore(tmp_path, max_projects=10))
    project, original = _seed(service)
    service.decide(project, [_choice("hello.py", [2], ReviewAction.APPROVE)])
    restored = service.restore(project)
    assert restored.files[0].python == original
    assert restored.decisions == []
    convert = next(item for item in project.runs if item.kind == RunKind.CONVERT)
    assert convert.files[0].python == original


def test_verify_runs_the_reviewed_python_until_restore(tmp_path, monkeypatch):
    from legacylift.storage import ProjectStore

    service = ProjectService(ProjectStore(tmp_path, max_projects=10))
    project, original = _seed(service)
    seen: list[str] = []

    def fake_verify(_runner, _project, files):
        seen.append(files[0].python)
        return RunStatus.NOT_VERIFIED, []

    monkeypatch.setattr("legacylift.services.projects.verify_project", fake_verify)
    service.decide(project, [_choice("hello.py", [2], ReviewAction.APPROVE)])
    service.verify(project)
    service.restore(project)
    service.verify(project)
    assert seen == ["print(1)\nprint(fee)\nprint(3)\n", original]


def test_review_decision_routes_save_and_restore(tmp_path):
    from helpers import make_client

    client = make_client(tmp_path)
    service = client.app.state.project_service
    project, original = _seed(service)
    saved = client.post(
        f"/api/projects/{project.id}/review-decisions",
        json={
            "decisions": [{"python_name": "hello.py", "python_lines": [2], "decision": "approve"}]
        },
    )
    assert saved.status_code == 200
    assert saved.json()["files"][0]["python"] == "print(1)\nprint(fee)\nprint(3)\n"
    convert = client.get(f"/api/projects/{project.id}/runs/1")
    assert convert.json()["files"][0]["python"] == original
    restored = client.post(f"/api/projects/{project.id}/review-decisions/restore")
    assert restored.status_code == 200
    assert restored.json()["files"][0]["python"] == original
    assert restored.json()["decisions"] == []


def test_approving_todo_fix_clears_resolved_notes_and_sets_draft_status(tmp_path):
    from legacylift.storage import ProjectStore

    service = ProjectService(ProjectStore(tmp_path, max_projects=10))
    project = service.create_project("TodoClear")
    draft = ConvertedProjectFile(
        source_file_id="1",
        source_name="audit.cbl",
        python_name="audit.py",
        program_name="AUDIT",
        python="x = 1\n# TODO: COBOL line 16: STRING A B INTO C\nprint(x)\n",
        notes=["Line 16: STRING A B INTO C"],
        status=RunStatus.REVIEW_REQUIRED,
    )
    service._save_run(project, RunKind.CONVERT, RunStatus.REVIEW_REQUIRED, [draft])
    service._save_run(
        project,
        RunKind.AI_REVIEW,
        RunStatus.CONCERNS,
        reviews=[
            FileReview(
                source_name="audit.cbl",
                python_name="audit.py",
                concerns=[
                    LineFinding(
                        cobol_lines=[16],
                        python_lines=[2],
                        detail="Join strings.",
                        suggestion="c = f'{a}{b}'",
                    )
                ],
            )
        ],
    )
    run = service.decide(project, [_choice("audit.py", [2], ReviewAction.APPROVE)])
    assert run.status == RunStatus.DRAFT
    assert run.files[0].status == RunStatus.DRAFT
    assert run.files[0].notes == []
    assert "# TODO:" not in run.files[0].python


def test_multidirectional_approve_decline_restore_and_verify(tmp_path, monkeypatch):
    from legacylift.storage import ProjectStore

    service = ProjectService(ProjectStore(tmp_path, max_projects=10))
    project, original = _seed(service)
    seen: list[str] = []

    def fake_verify(_runner, _project, files):
        seen.append(files[0].python)
        return RunStatus.VERIFIED, []

    monkeypatch.setattr("legacylift.services.projects.verify_project", fake_verify)

    # Approve -> Verify uses approved Python
    approved = service.decide(project, [_choice("hello.py", [2], ReviewAction.APPROVE)])
    assert approved.files[0].python == "print(1)\nprint(fee)\nprint(3)\n"
    service.verify(project)

    # Switch direction: Decline the same concern -> reverts line 2 back to original draft
    declined = service.decide(project, [_choice("hello.py", [2], ReviewAction.DECLINE)])
    assert declined.files[0].python == original
    assert declined.decisions[0].decision == ReviewAction.DECLINE
    service.verify(project)

    # Re-approve -> Restore -> Re-approve -> Verify
    reapproved = service.decide(project, [_choice("hello.py", [2], ReviewAction.APPROVE)])
    assert reapproved.files[0].python == "print(1)\nprint(fee)\nprint(3)\n"
    restored = service.restore(project)
    assert restored.files[0].python == original
    assert restored.decisions == []
    final_approve = service.decide(project, [_choice("hello.py", [2], ReviewAction.APPROVE)])
    assert final_approve.files[0].python == "print(1)\nprint(fee)\nprint(3)\n"
    service.verify(project)

    assert seen == [
        "print(1)\nprint(fee)\nprint(3)\n",
        original,
        "print(1)\nprint(fee)\nprint(3)\n",
    ]


def _choice(python_name: str, python_lines: list[int], decision: ReviewAction):
    from legacylift.models import ReviewDecision

    return ReviewDecision(python_name=python_name, python_lines=python_lines, decision=decision)
